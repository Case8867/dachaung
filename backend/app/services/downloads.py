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

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import permissions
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
        return True
    if record.patient_id and permissions.has_permission(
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


def _is_batch_uploader(db: Session, viewer: User, batch_id: str) -> bool:
    from app.models import UploadBatch

    batch = db.get(UploadBatch, batch_id)
    return batch is not None and batch.uploader_id == viewer.id


def consume_download(db: Session, token_value: str, storage_key: str) -> tuple[bytes, str]:
    if not token_value:
        raise ApiError(401, "缺少下载令牌，请重新打开资料")
    token = db.scalar(select(DownloadToken).where(DownloadToken.token == token_value))
    if token is None or token.storage_key != storage_key:
        raise ApiError(403, "下载令牌无效")
    if token.expires_at <= utcnow():
        raise ApiError(403, "下载链接已过期，请重新打开资料")

    viewer = db.get(User, token.user_id)
    if viewer is None or viewer.disabled:
        raise ApiError(403, "账号不可用")

    content_type = ""
    if token.resource_type == RESOURCE_RECORD:
        record = db.get(MedicalRecord, token.resource_id)
        if record is None or record.storage_key != storage_key:
            raise ApiError(404, "资料不存在")
        if not _record_allowed(db, viewer, record):
            raise ApiError(403, "无权访问该资料")
        content_type = record.content_type
    elif token.resource_type == RESOURCE_PICKUP:
        from app.models import Order

        pickup = db.get(OrderPickupLog, token.resource_id)
        if pickup is None or pickup.receipt_object_key != storage_key:
            raise ApiError(404, "凭证不存在")
        order = db.get(Order, pickup.order_id)
        if not _pickup_allowed(viewer, pickup, order):
            raise ApiError(403, "无权访问该凭证")
        content_type = pickup.receipt_content_type
    elif token.resource_type == RESOURCE_IMAGE:
        image = db.get(RecordImage, token.resource_id)
        if image is None or image.object_key != storage_key:
            raise ApiError(404, "照片不存在")
        allowed = _is_batch_uploader(db, viewer, image.batch_id)
        if not allowed and image.patient_id:
            allowed = permissions.has_permission(
                db, viewer, image.patient_id, permissions.HEALTH_VIEW
            )
        if not allowed:
            raise ApiError(403, "无权访问该照片")
        content_type = image.content_type
    else:
        raise ApiError(403, "下载令牌无效")

    token.used_at = utcnow()
    db.commit()
    try:
        data = get_storage().get(storage_key)
    except StorageError as exc:
        raise ApiError(404, "文件不存在") from exc
    return data, content_type or "application/octet-stream"
