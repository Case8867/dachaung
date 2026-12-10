"""健康档案：批次上传、待确认夹、合并/拆分、确认归档（手册 §11）。

关键约束：
- 原始照片只新增、不覆盖；确认结果写结构化字段与版本；
- 待确认资料（`ORIGINAL_UPLOAD` / `AI_EXTRACTED_PENDING` / `PROVIDER_NOTE_PENDING`）
  不得作为已核实事实参与后续分析；
- 就诊日期由用户明确填写，缺失时保留为空并提示补充，绝不用上传时间回填。
"""

import hashlib
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import permissions, states
from app.core.responses import ApiError
from app.core.security import new_id, utcnow
from app.core.storage import StorageError, get_storage
from app.core.timeutil import parse_local_date
from app.models import RecordImage, RecordExtraction, UploadBatch, User
from app.models.business import MedicalRecord
from app.models.health import BATCH_CONFIRMED, BATCH_PENDING, BATCH_UPLOADING, IMAGE_OK
from app.models.infra import RESOURCE_IMAGE
from app.services.patients import ensure_self_profile, resolve_patient
from app.services.records import MAX_FILE_SIZE, _detect_image

UNVERIFIED = states.UNVERIFIED_STATES
RECORD_TYPES = {
    "outpatient": "门诊检查报告",
    "lab": "检验报告",
    "imaging": "影像检查报告",
    "discharge": "出院小结",
    "prescription": "处方与用药记录",
    "other": "其他就诊资料",
}


def _require_manage(db: Session, viewer: User, patient_id: str) -> None:
    if not permissions.has_permission(
        db, viewer, patient_id, permissions.RECORD_MANAGE
    ):
        raise ApiError(403, "无权管理该就诊人的健康档案")


def _patient_for(db: Session, viewer: User, patient_ref: str):
    if not patient_ref:
        return ensure_self_profile(db, viewer)
    profile = resolve_patient(db, viewer, patient_ref)
    _require_manage(db, viewer, profile.id)
    return profile


def create_batch(db: Session, viewer: User, payload: dict) -> dict:
    profile = _patient_for(db, viewer, str(payload.get("patientId") or ""))
    source = str(payload.get("uploadSource") or "album")
    if source not in ("camera", "album", "order"):
        raise ApiError(422, "上传来源无效")
    order_id = str(payload.get("orderId") or "")
    if source == "order":
        from app.models import Order

        order = db.get(Order, order_id) if order_id else None
        if order is None or order.guide_id == "":
            raise ApiError(422, "订单不存在或尚未接单")
        if viewer.role != "guide" or viewer.guide_id != order.guide_id:
            raise ApiError(403, "仅接单陪诊师可上传本次就诊资料")
        if not order.provider_upload_consent:
            raise ApiError(403, "患者未授权本次订单上传资料")
        if order.status not in (
            states.ORDER_WAIT_SERVICE,
            states.ORDER_IN_SERVICE,
            states.ORDER_PENDING_CONFIRM,
        ):
            raise ApiError(409, "订单已结束，上传权限已失效")
        profile_id = order.patient_id
    else:
        profile_id = profile.id

    batch = UploadBatch(
        id=new_id("batch"),
        patient_id=profile_id,
        uploader_id=viewer.id,
        upload_source=source,
        order_id=order_id,
        status=BATCH_UPLOADING,
        total_images=0,
    )
    db.add(batch)
    db.commit()
    return serialize_batch(db, viewer, batch, [])


def _revalidate_order_batch(db: Session, viewer: User, batch) -> None:
    """追加照片前复查：订单仍履约、授权仍有效、身份未变。"""
    if batch.upload_source != "order" or not batch.order_id:
        return
    from app.models import Order

    order = db.get(Order, batch.order_id)
    if order is None or not order.provider_upload_consent:
        raise ApiError(403, "患者未授权本次订单上传资料")
    if order.status not in (
        states.ORDER_WAIT_SERVICE,
        states.ORDER_IN_SERVICE,
        states.ORDER_PENDING_CONFIRM,
    ):
        raise ApiError(409, "订单已结束，上传权限已失效")
    if viewer.role != "guide" or viewer.guide_id != order.guide_id:
        raise ApiError(403, "仅接单陪诊师可上传本次就诊资料")


def add_image(db: Session, viewer: User, batch_id: str, data: bytes) -> dict:
    batch = db.get(UploadBatch, batch_id)
    if batch is None:
        raise ApiError(404, "上传批次不存在")
    if batch.uploader_id != viewer.id:
        raise ApiError(403, "仅上传人可继续上传")
    if batch.status in (BATCH_CONFIRMED, "ABANDONED"):
        raise ApiError(409, "该批次已提交确认，不能继续上传")
    _revalidate_order_batch(db, viewer, batch)
    if not data:
        raise ApiError(422, "图片内容为空")
    if len(data) > MAX_FILE_SIZE:
        raise ApiError(413, "图片大小超出 10 MiB 限制")
    extension = _detect_image(data)
    object_key = f"{new_id('img')}.{extension}"
    content_type = "image/jpeg" if extension == "jpeg" else "image/png"
    try:
        get_storage().put(object_key, data, content_type)
    except StorageError as exc:
        raise ApiError(500, "照片存储失败") from exc

    image = RecordImage(
        id=new_id("img"),
        batch_id=batch.id,
        patient_id=batch.patient_id,
        object_key=object_key,
        content_type=content_type,
        file_size=len(data),
        file_hash=hashlib.sha256(data).hexdigest(),
        page_order=batch.total_images,
        quality_status=IMAGE_OK,
    )
    db.add(image)
    batch.total_images += 1
    batch.status = BATCH_PENDING
    batch.updated_at = utcnow()
    db.commit()
    return serialize_image(db, viewer, image)


def serialize_image(db: Session, viewer: User, image: RecordImage) -> dict:
    from app.services.downloads import issue_download

    url = issue_download(db, viewer, RESOURCE_IMAGE, image.id, image.object_key)
    return {
        "id": image.id,
        "batchId": image.batch_id,
        "recordId": image.record_id,
        "pageOrder": image.page_order,
        "qualityStatus": image.quality_status,
        "url": url,
    }


def serialize_batch(
    db: Session, viewer: User, batch: UploadBatch, images: list[RecordImage]
) -> dict:
    return {
        "id": batch.id,
        "patientId": batch.patient_id,
        "status": batch.status,
        "uploadSource": batch.upload_source,
        "orderId": batch.order_id,
        "totalImages": batch.total_images,
        "images": [serialize_image(db, viewer, image) for image in images],
    }


def recognition_result(db: Session, viewer: User, batch_id: str) -> dict:
    """首次识别结果。没有 OCR 供应商时如实返回"待人工确认"，不编造字段。"""
    batch = db.get(UploadBatch, batch_id)
    if batch is None:
        raise ApiError(404, "上传批次不存在")
    _require_manage(db, viewer, batch.patient_id)
    extraction = db.scalar(
        select(RecordExtraction)
        .where(RecordExtraction.batch_id == batch.id)
        .order_by(RecordExtraction.created_at.desc())
    )
    if extraction is None:
        extraction = RecordExtraction(
            id=new_id("extract"),
            batch_id=batch.id,
            extracted_json={},
            model_version="",
            confidence=None,
            review_status="pending_manual",
        )
        db.add(extraction)
        db.commit()
    return {
        "batchId": batch.id,
        "reviewStatus": extraction.review_status,
        "modelVersion": extraction.model_version,
        "confidence": extraction.confidence,
        "candidates": extraction.extracted_json,
        "note": "未配置 OCR 供应商时只能人工补全医院与就诊日期",
    }


def confirm_batch(db: Session, viewer: User, batch_id: str, payload: dict) -> dict:
    """把批次里的照片分组为若干资料并归档（同一份多页合并、不同报告拆分）。"""
    batch = db.get(UploadBatch, batch_id)
    if batch is None:
        raise ApiError(404, "上传批次不存在")
    if batch.uploader_id != viewer.id:
        raise ApiError(403, "仅上传人可提交确认")
    if batch.status == BATCH_CONFIRMED:
        raise ApiError(409, "该批次已确认归档")
    _require_manage(db, viewer, batch.patient_id)

    groups = payload.get("records")
    if not isinstance(groups, list) or not groups:
        raise ApiError(422, "请把照片归类到至少一份资料")
    images = list(
        db.scalars(select(RecordImage).where(RecordImage.batch_id == batch.id)).all()
    )
    if not images:
        raise ApiError(422, "该批次还没有照片")
    by_id = {image.id: image for image in images}

    grouped_ids: set[str] = set()
    created: list[MedicalRecord] = []
    for group in groups:
        title = str(group.get("title") or "").strip()
        if not title:
            raise ApiError(422, "资料名称不能为空")
        record_type = str(group.get("recordType") or "other")
        if record_type not in RECORD_TYPES:
            raise ApiError(422, "资料类型无效")
        visit_date = group.get("visitDate")
        parsed_date: date | None = parse_local_date(visit_date) if visit_date else None
        if parsed_date is not None and parsed_date > _today():
            raise ApiError(422, "就诊日期不能晚于今天")
        image_ids = group.get("imageIds") or []
        if not image_ids:
            raise ApiError(422, "每份资料至少包含一张照片")
        selected = []
        for image_id in image_ids:
            image = by_id.get(image_id)
            if image is None:
                raise ApiError(422, "照片不属于该批次")
            if image.id in grouped_ids:
                raise ApiError(422, "同一张照片不能用两份资料重复归档")
            grouped_ids.add(image.id)
            selected.append(image)

        record = MedicalRecord(
            id=new_id("record"),
            owner_id=viewer.id,
            patient_id=batch.patient_id,
            title=title[:120],
            hospital=str(group.get("hospital") or "")[:128],
            patient_name=str(group.get("patientName") or "")[:64],
            record_date=parsed_date or _fallback_date(parsed_date),
            visit_date_provided=parsed_date is not None,
            storage_key=selected[0].object_key,
            content_type=selected[0].content_type,
            file_size=sum(image.file_size for image in selected),
            upload_batch_id=batch.id,
            hospital_branch_id=str(group.get("hospitalBranchId") or "")[:48],
            department=str(group.get("department") or "")[:64],
            record_type=record_type,
            source_type=str(group.get("sourceType") or "USER_UPLOAD"),
            verification_status=states.VERIFICATION_AI_PENDING,
            uploader_id=viewer.id,
            version=1,
        )
        db.add(record)
        db.flush()
        for image in selected:
            image.record_id = record.id
        created.append(record)

    leftover = [image.id for image in images if image.id not in grouped_ids]
    if leftover:
        raise ApiError(422, "还有照片未归类，请全部归档或删除")

    batch.status = BATCH_CONFIRMED
    batch.updated_at = utcnow()
    db.commit()
    return {
        "batch": serialize_batch(db, viewer, batch, images),
        "records": [serialize_record(record) for record in created],
    }


def _today() -> date:
    from app.core.timeutil import today_local

    return today_local()


def _fallback_date(parsed: date | None) -> date:
    """未填就诊日期时用建档日占位，但 `verification_status` 保持待确认并提示补充。"""
    return parsed or _today()


def serialize_record(record: MedicalRecord) -> dict:
    return {
        "id": record.id,
        "patientId": record.patient_id,
        "title": record.title,
        "hospital": record.hospital,
        "patientName": record.patient_name,
        "recordDate": record.record_date.isoformat(),
        "visitDateProvided": bool(record.visit_date_provided),
        "recordType": record.record_type,
        "department": record.department,
        "hospitalBranchId": record.hospital_branch_id,
        "sourceType": record.source_type,
        "verificationStatus": record.verification_status,
        "confirmedAt": record.confirmed_at.isoformat() + "Z" if record.confirmed_at else None,
        "version": record.version,
        "images": [],
    }


def images_for(
    db: Session, viewer: User, record_ids: list[str]
) -> dict[str, list[dict]]:
    if not record_ids:
        return {}
    rows = db.scalars(
        select(RecordImage)
        .where(RecordImage.record_id.in_(record_ids))
        .order_by(RecordImage.page_order)
    ).all()
    result: dict[str, list[dict]] = {}
    for row in rows:
        result.setdefault(row.record_id or "", []).append(serialize_image(db, viewer, row))
    return result


def list_pending(db: Session, viewer: User, patient_id: str) -> list[dict]:
    profile = resolve_patient(db, viewer, patient_id)
    if profile.id != viewer.id and not permissions.has_permission(
        db, viewer, profile.id, permissions.HEALTH_VIEW
    ):
        raise ApiError(403, "无权查看该就诊人的健康资料")
    rows = db.scalars(
        select(MedicalRecord)
        .where(
            MedicalRecord.patient_id == profile.id,
            MedicalRecord.verification_status.in_(UNVERIFIED),
        )
        .order_by(MedicalRecord.created_at.desc())
    ).all()
    images = images_for(db, viewer, [row.id for row in rows])
    return [{**serialize_record(row), "images": images.get(row.id, [])} for row in rows]


def update_metadata(db: Session, viewer: User, record_id: str, payload: dict) -> dict:
    record = _managed_record(db, viewer, record_id)
    changed = False
    if "title" in payload:
        title = str(payload["title"] or "").strip()
        if not title or len(title) > 120:
            raise ApiError(422, "资料名称无效")
        record.title = title
        changed = True
    if "hospital" in payload:
        record.hospital = str(payload["hospital"] or "")[:128]
        changed = True
    if "department" in payload:
        record.department = str(payload["department"] or "")[:64]
        changed = True
    if "hospitalBranchId" in payload:
        record.hospital_branch_id = str(payload["hospitalBranchId"] or "")[:48]
        changed = True
    if "recordType" in payload:
        record_type = str(payload["recordType"] or "")
        if record_type not in RECORD_TYPES:
            raise ApiError(422, "资料类型无效")
        record.record_type = record_type
        changed = True
    if "visitDate" in payload:
        raw = payload["visitDate"]
        if raw:
            parsed = parse_local_date(str(raw))
            if parsed > _today():
                raise ApiError(422, "就诊日期不能晚于今天")
            record.record_date = parsed
            record.visit_date_provided = True
        changed = True
    if changed:
        record.version += 1
        record.verification_status = states.VERIFICATION_AI_PENDING
        db.commit()
    return serialize_record(record)


def merge_images(db: Session, viewer: User, record_id: str, image_ids: list[str]) -> dict:
    record = _managed_record(db, viewer, record_id)
    images = _load_images(db, image_ids)
    for image in images:
        if image.patient_id != record.patient_id:
            raise ApiError(422, "只能合并同一就诊人的照片")
        image.record_id = record.id
    record.version += 1
    db.commit()
    return serialize_record(record)


def split_images(db: Session, viewer: User, record_id: str, image_ids: list[str]) -> dict:
    record = _managed_record(db, viewer, record_id)
    images = _load_images(db, image_ids)
    for image in images:
        if image.record_id != record.id:
            raise ApiError(422, "只能拆分本资料内的照片")
    if len(images) >= _count_images(db, record.id):
        raise ApiError(422, "不能把全部照片拆出去，原资料会变为空")
    new_record = MedicalRecord(
        id=new_id("record"),
        owner_id=record.owner_id,
        patient_id=record.patient_id,
        title=record.title + "（拆分）",
        hospital=record.hospital,
        patient_name=record.patient_name,
        record_date=record.record_date,
        storage_key=images[0].object_key,
        content_type=images[0].content_type,
        file_size=sum(image.file_size for image in images),
        upload_batch_id=record.upload_batch_id,
        hospital_branch_id=record.hospital_branch_id,
        department=record.department,
        record_type=record.record_type,
        source_type=record.source_type,
        verification_status=states.VERIFICATION_AI_PENDING,
        uploader_id=viewer.id,
        version=1,
    )
    db.add(new_record)
    db.flush()
    for image in images:
        image.record_id = new_record.id
    record.version += 1
    db.commit()
    return {"record": serialize_record(record), "newRecord": serialize_record(new_record)}


def _count_images(db: Session, record_id: str) -> int:
    return len(
        db.scalars(select(RecordImage.id).where(RecordImage.record_id == record_id)).all()
    )


def confirm_record(db: Session, viewer: User, record_id: str) -> dict:
    record = _managed_record(db, viewer, record_id)
    if not record.visit_date_provided:
        raise ApiError(422, "请先补充就诊日期，不能用上传时间代替")
    record.verification_status = states.VERIFICATION_USER_CONFIRMED
    record.confirmed_by = viewer.id
    record.confirmed_at = utcnow()
    record.version += 1
    db.commit()
    return serialize_record(record)


def _managed_record(db: Session, viewer: User, record_id: str) -> MedicalRecord:
    record = db.get(MedicalRecord, record_id)
    if record is None:
        raise ApiError(404, "资料不存在")
    if record.patient_id is None:
        raise ApiError(404, "资料不存在")
    _require_manage(db, viewer, record.patient_id)
    return record


def _load_images(db: Session, image_ids: list[str]) -> list[RecordImage]:
    if not image_ids:
        raise ApiError(422, "请选择照片")
    rows = list(
        db.scalars(select(RecordImage).where(RecordImage.id.in_(image_ids))).all()
    )
    if len(rows) != len(set(image_ids)):
        raise ApiError(422, "照片不存在")
    return rows
