import re
from pathlib import Path

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core import permissions, states
from app.core.access import family_records_access, has_active_binding
from app.core.audit import write_audit
from app.core.responses import ApiError
from app.core.ratelimit import check_rate
from app.core.security import new_id, utcnow
from app.core.storage import StorageError, get_storage
from app.core.timeutil import parse_local_date, today_local
from app.models import MedicalRecord, RecordGrant, User
from app.models.infra import RESOURCE_RECORD

MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_VISIT_AGE_DAYS = 365 * 10
_SAFE_KEY = re.compile(r"^[A-Za-z0-9_-]+\.(jpg|jpeg|png)$")
_MAGIC = {
    "jpeg": b"\xff\xd8\xff",
    "png": b"\x89PNG\r\n\x1a\n",
}


def _require_user(viewer: User, message: str) -> None:
    if viewer.role != "user":
        raise ApiError(403, message)


def _detect_image(data: bytes) -> str:
    for extension, magic in _MAGIC.items():
        if data.startswith(magic):
            return extension
    raise ApiError(422, "文件不是有效的 JPEG 或 PNG 图片")


def validate_visit_date(value: str):
    """资料日期只能由用户明确提供，禁止用上传时间冒充（手册 11.3）。"""
    visit_date = parse_local_date(value)
    if visit_date > today_local():
        raise ApiError(422, "资料日期不能晚于今天")
    if (today_local() - visit_date).days > MAX_VISIT_AGE_DAYS:
        raise ApiError(422, "资料日期过早，请确认后重试")
    return visit_date


def resolve_patient_for_record(db: Session, viewer: User, patient_id: str = ""):
    """资料归属的就诊人：默认本人；为他人建档需要"健康档案管理"权限。"""
    from app.services.patients import ensure_self_profile, resolve_patient

    if not patient_id:
        return ensure_self_profile(db, viewer)
    profile = resolve_patient(db, viewer, patient_id)
    if profile.self_user_id != viewer.id and not permissions.has_permission(
        db, viewer, profile.id, permissions.RECORD_MANAGE
    ):
        raise ApiError(403, "无权为该就诊人上传资料")
    return profile


def list_records(db: Session, viewer: User) -> list[MedicalRecord]:
    _require_user(viewer, "仅普通用户可访问病历资料")
    grants = db.scalars(
        select(RecordGrant).where(
            RecordGrant.recipient_id == viewer.id,
            RecordGrant.revoked_at.is_(None),
            RecordGrant.expires_at > utcnow(),
        )
    ).all()
    # 依赖家庭关系的共享必须仍存在有效绑定
    granted_ids = [
        grant.record_id
        for grant in grants
        if has_active_binding(db, viewer.id, grant.owner_id)
    ]
    return list(
        db.scalars(
            select(MedicalRecord)
            .where(
                or_(
                    MedicalRecord.owner_id == viewer.id,
                    MedicalRecord.id.in_(granted_ids),
                )
            )
            .order_by(MedicalRecord.created_at.desc())
        ).all()
    )


def list_patient_records(db: Session, viewer: User, patient_id: str) -> list[MedicalRecord]:
    """按就诊人列出已归档资料（本人或持有效 HEALTH_VIEW 且绑定有效的家属）。"""
    _require_user(viewer, "仅普通用户可查看健康资料")
    from app.services.patients import resolve_patient

    profile = resolve_patient(db, viewer, patient_id)
    if not family_records_access(db, viewer, profile.id, permissions.HEALTH_VIEW):
        raise ApiError(403, "无权查看该就诊人的健康资料")
    rows = db.scalars(
        select(MedicalRecord)
        .where(MedicalRecord.patient_id == profile.id)
        .order_by(MedicalRecord.created_at.desc())
    ).all()
    # 已归档：排除待确认/识别中等未确认状态；历史无状态记录视为已归档
    return [
        row
        for row in rows
        if (row.verification_status or "") not in states.UNVERIFIED_STATES
    ]


def create_json_record(
    db: Session,
    viewer: User,
    title: str,
    hospital: str,
    patient_name: str,
    record_date: str,
    patient_id: str = "",
) -> MedicalRecord:
    """创建仅含元数据、无图片的病历条目（对应前端 api.createRecord）。

    图片上传走 :func:`upload_record`；此路径用于前端以 JSON 提交的资料条目。
    storage_key 仅作占位以满足唯一非空约束，不指向真实文件，
    因此详情接口不会返回可访问的 previewUrl。
    """
    _require_user(viewer, "仅普通用户可创建病历资料")
    check_rate(db, viewer.id, "record_upload", 10)
    name = (title or "").strip()
    if not name or len(name) > 120:
        raise ApiError(422, "资料类别无效")
    patient = resolve_patient_for_record(db, viewer, patient_id)

    record = MedicalRecord(
        id=new_id("record"),
        owner_id=viewer.id,
        patient_id=patient.id,
        title=name,
        hospital=(hospital or "").strip(),
        patient_name=(patient_name or "").strip() or patient.display_name or viewer.name,
        record_date=validate_visit_date(record_date),
        storage_key=new_id("meta"),
        content_type="",
        file_size=0,
    )
    db.add(record)
    db.commit()
    return record


def upload_record(
    db: Session,
    viewer: User,
    title: str,
    data: bytes,
    visit_date: str,
    patient_id: str = "",
) -> MedicalRecord:
    _require_user(viewer, "仅普通用户可上传病历资料")
    check_rate(db, viewer.id, "record_upload", 10)
    name = (title or "").strip()
    if not name or len(name) > 120:
        raise ApiError(422, "资料类别无效")
    if not data or len(data) > MAX_FILE_SIZE:
        raise ApiError(413, "图片大小超出 10 MiB 限制")
    parsed_date = validate_visit_date(visit_date)
    patient = resolve_patient_for_record(db, viewer, patient_id)

    extension = _detect_image(data)
    storage_key = f"{new_id('rec')}.{extension}"
    content_type = "image/jpeg" if extension == "jpeg" else "image/png"
    storage = get_storage()
    try:
        storage.put(storage_key, data, content_type)
    except StorageError as exc:
        raise ApiError(500, "病历存储失败") from exc

    record = MedicalRecord(
        id=new_id("record"),
        owner_id=viewer.id,
        patient_id=patient.id,
        title=name,
        hospital="",
        patient_name=patient.display_name or viewer.name,
        record_date=parsed_date,
        storage_key=storage_key,
        content_type=content_type,
        file_size=len(data),
    )
    db.add(record)
    try:
        db.commit()
    except Exception:
        try:
            storage.delete(storage_key)
        except StorageError:
            pass
        db.rollback()
        raise
    return record


def preview_url(db: Session, viewer: User, record: MedicalRecord) -> str:
    """签发短时效下载地址（令牌绑定用户与资料）。"""
    from app.services.downloads import issue_download

    return issue_download(db, viewer, RESOURCE_RECORD, record.id, record.storage_key)


def get_record(db: Session, viewer: User, record_id: str) -> tuple[MedicalRecord, str | None]:
    _require_user(viewer, "仅普通用户可查看病历资料")
    record = db.get(MedicalRecord, record_id)
    if not record:
        raise ApiError(404, "病历资料不存在")
    if record.owner_id != viewer.id:
        grant = db.scalar(
            select(RecordGrant).where(
                RecordGrant.record_id == record_id,
                RecordGrant.recipient_id == viewer.id,
                RecordGrant.revoked_at.is_(None),
                RecordGrant.expires_at > utcnow(),
            )
        )
        allowed = bool(grant) and has_active_binding(db, viewer.id, grant.owner_id)
        if not allowed and record.patient_id:
            allowed = family_records_access(
                db, viewer, record.patient_id, permissions.HEALTH_VIEW
            )
        if not allowed:
            raise ApiError(404, "病历资料不存在")
    write_audit(
        db,
        viewer,
        "record.view",
        "medical_record",
        record.id,
        purpose="查看病历详情",
        detail={"patientId": record.patient_id or ""},
    )
    db.commit()
    # 纯元数据条目（前端 JSON 建档）没有真实图片，不生成无法访问的预览链接
    if not record.content_type or record.file_size <= 0:
        return record, None
    return record, preview_url(db, viewer, record)


def read_download(db: Session, storage_key: str, token: str) -> tuple[bytes, str]:
    """下载入口：令牌 + 下载时二次授权校验，返回字节流与内容类型。"""
    from app.services.downloads import consume_download

    return consume_download(db, token, storage_key)
