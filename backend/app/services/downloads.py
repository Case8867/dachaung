"""短时效下载令牌（M7.2.2）。

流程：
1. 业务接口先做身份/归属/授权校验，再签发令牌（绑定 user + 资源 + 存储键）；
2. 客户端用 `GET /records/files/{key}?token=...` 下载；
3. 下载时**再次**校验令牌、过期时间、用户状态、资源归属/家庭授权，然后由
   存储适配器读出字节流返回（不暴露对象存储地址）。

这样即使 URL 泄露，也只在有效期内可用，且仍受患者授权约束。
"""

from __future__ import annotations

import secrets
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core import permissions
from app.core.access import family_records_access, has_active_binding
from app.core.audit import write_audit
from app.core.config import get_settings
from app.core.responses import ApiError
from app.core.security import new_id, utcnow
from app.core.storage import StorageError, get_storage
from app.models import DownloadToken, MedicalRecord, OrderPickupLog, RecordImage, User
from app.models.infra import RESOURCE_IMAGE, RESOURCE_PICKUP, RESOURCE_RECORD


def _base_url() -> str:
    settings = get_settings()
    return (settings.public_base_url or "http://127.0.0.1:8000").rstrip("/")


def issue_download(
    db: Session,
    viewer: User,
    resource_type: str,
    resource_id: str,
    storage_key: str,
) -> str:
    """签发下载 URL；调用前必须已完成授权校验。"""
    settings = get_settings()
    token = DownloadToken(
        id=new_id("dl"),
        token=secrets.token_urlsafe(24),
        resource_type=resource_type,
        resource_id=resource_id,
        storage_key=storage_key,
        user_id=viewer.id,
        expires_at=utcnow() + timedelta(seconds=max(30, settings.download_token_ttl_seconds)),
    )
    db.add(token)
    db.commit()
    return f"{_base_url()}/api/v1/records/files/{storage_key}?token={token.token}"


def _record_allowed(db: Session, viewer: User, record: MedicalRecord) -> bool:
    if record.owner_id == viewer.id:
        return True
    from app.models import RecordGrant

    grant = db.scalar(
        select(RecordGrant).where(
            RecordGrant.record_id == record.id,
            RecordGrant.recipient_id == viewer.id,
            RecordGrant.revoked_at.is_(None),
            RecordGrant.expires_at > utcnow(),
        )
    )
    if grant is not None:
        return has_active_binding(db, viewer.id, grant.owner_id)
    if record.patient_id and family_records_access(
        db, viewer, record.patient_id, permissions.HEALTH_VIEW
    ):
        return True
    return False


def _pickup_allowed(viewer: User, pickup: OrderPickupLog, order) -> bool:
    if order is None:
        return False
    if order.owner_id == viewer.id:
        return True
    return bool(viewer.role == "guide" and viewer.guide_id and viewer.guide_id == order.guide_id)


def _guide_upload_still_valid(db: Session, viewer: User, batch) -> bool:
    """陪诊师上传的批次：订单仍在履约且上传授权仍有效。"""
    if batch.upload_source != "order" or not batch.order_id:
        return True
    from app.models import Order

    order = db.get(Order, batch.order_id)
    if order is None or not order.provider_upload_consent:
        return False
    if order.status not in ("WAIT_SERVICE", "IN_SERVICE", "PENDING_CONFIRM"):
        return False
    return bool(
        viewer.role == "guide" and viewer.guide_id and viewer.guide_id == order.guide_id
    )


def _image_allowed(db: Session, viewer: User, image: RecordImage) -> bool:
    from app.models import UploadBatch

    batch = db.get(UploadBatch, image.batch_id)
    if (
        batch is not None
        and batch.uploader_id == viewer.id
        and _guide_upload_still_valid(db, viewer, batch)
    ):
        return True
    if image.patient_id and family_records_access(
        db, viewer, image.patient_id, permissions.HEALTH_VIEW
    ):
        return True
    return False


def _claim_token(db: Session, token_value: str, storage_key: str) -> DownloadToken:
    """原子认领一次性令牌：只有未使用且未过期的令牌能更新成功。"""
    token = db.scalar(select(DownloadToken).where(DownloadToken.token == token_value))
    if token is None or token.storage_key != storage_key:
        raise ApiError(403, "下载令牌无效")
    was_used = token.used_at is not None
    was_expired = token.expires_at <= utcnow()
    claimed = db.execute(
        update(DownloadToken)
        .where(
            DownloadToken.token == token_value,
            DownloadToken.storage_key == storage_key,
            DownloadToken.used_at.is_(None),
            DownloadToken.expires_at > utcnow(),
        )
        .values(used_at=utcnow())
    )
    if claimed.rowcount != 1:
        db.rollback()
        if was_used:
            raise ApiError(403, "下载链接已使用，请重新打开资料")
        if was_expired:
            raise ApiError(403, "下载链接已过期，请重新打开资料")
        raise ApiError(403, "下载令牌无效")
    db.refresh(token)
    return token


def consume_download(db: Session, token_value: str, storage_key: str) -> tuple[bytes, str]:
    if not token_value:
        raise ApiError(401, "缺少下载令牌，请重新打开资料")
    token = _claim_token(db, token_value, storage_key)

    viewer = db.get(User, token.user_id)
    if viewer is None or viewer.disabled:
        db.rollback()
        raise ApiError(403, "账号不可用")

    content_type = ""
    if token.resource_type == RESOURCE_RECORD:
        record = db.get(MedicalRecord, token.resource_id)
        if record is None or record.storage_key != storage_key:
            db.rollback()
            raise ApiError(404, "资料不存在")
        if not _record_allowed(db, viewer, record):
            db.rollback()
            raise ApiError(403, "无权访问该资料")
        content_type = record.content_type
    elif token.resource_type == RESOURCE_PICKUP:
        from app.models import Order

        pickup = db.get(OrderPickupLog, token.resource_id)
        if pickup is None or pickup.receipt_object_key != storage_key:
            db.rollback()
            raise ApiError(404, "凭证不存在")
        order = db.get(Order, pickup.order_id)
        if not _pickup_allowed(viewer, pickup, order):
            db.rollback()
            raise ApiError(403, "无权访问该凭证")
        content_type = pickup.receipt_content_type
    elif token.resource_type == RESOURCE_IMAGE:
        image = db.get(RecordImage, token.resource_id)
        if image is None or image.object_key != storage_key:
            db.rollback()
            raise ApiError(404, "照片不存在")
        if not _image_allowed(db, viewer, image):
            db.rollback()
            raise ApiError(403, "无权访问该照片")
        content_type = image.content_type
    else:
        db.rollback()
        raise ApiError(403, "下载令牌无效")

    try:
        data = get_storage().get(storage_key)
    except StorageError as exc:
        # 存储读取失败视为可重试：回滚认领，不消耗一次性令牌
        db.rollback()
        raise ApiError(404, "文件不存在") from exc

    write_audit(
        db,
        viewer,
        "record.download",
        token.resource_type,
        token.resource_id,
        purpose="下载健康资料",
        detail={"storageKey": storage_key},
    )
    db.commit()
    return data, content_type or "application/octet-stream"
