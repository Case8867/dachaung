"""单份病历资料的可撤回共享（保留自旧「家庭授权」实现）。

手册的正式权限模型在 `family_authorizations`（M1 引入）；本模块只保留
「把某一条资料临时分享给已绑定家属」这一条能力，前端首期不提供入口。
"""

import secrets
from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.responses import ApiError
from app.core.security import utcnow
from app.models import Binding, MedicalRecord, RecordGrant, User


def _active_binding(db: Session, owner_id: str, recipient_id: str) -> bool:
    return (
        db.scalar(
            select(Binding).where(
                Binding.requester_id == owner_id,
                Binding.target_id == recipient_id,
                Binding.state == "active",
            )
        )
        is not None
    )


def create_grant(db: Session, viewer: User, record_id: str, payload: dict) -> dict:
    record = db.get(MedicalRecord, record_id)
    if not record or record.owner_id != viewer.id:
        raise ApiError(404, "病历不存在")
    recipient_id = payload.get("recipientId")
    if not recipient_id:
        raise ApiError(422, "请选择接收人")
    if not _active_binding(db, viewer.id, recipient_id):
        raise ApiError(403, "仅可分享给已确认的家庭成员")
    days = payload.get("expiresInDays", 7)
    try:
        days = int(days)
    except (TypeError, ValueError):
        raise ApiError(422, "有效期无效") from None
    if days < 1 or days > 90:
        raise ApiError(422, "有效期须在 1 至 90 天")
    grant = RecordGrant(
        id="grant_" + secrets.token_hex(8),
        record_id=record_id,
        owner_id=viewer.id,
        recipient_id=recipient_id,
        expires_at=utcnow() + timedelta(days=days),
    )
    db.add(grant)
    db.commit()
    return {"id": grant.id, "expiresAt": grant.expires_at.isoformat() + "Z"}


def list_grants(db: Session, viewer: User) -> list[dict]:
    rows = db.scalars(
        select(RecordGrant).where(
            or_(RecordGrant.owner_id == viewer.id, RecordGrant.recipient_id == viewer.id)
        )
    ).all()
    result = []
    for row in rows:
        record = db.get(MedicalRecord, row.record_id)
        result.append(
            {
                "id": row.id,
                "recordId": row.record_id,
                "title": getattr(record, "title", ""),
                "direction": "outgoing" if row.owner_id == viewer.id else "incoming",
                "expiresAt": row.expires_at.isoformat() + "Z",
                "revoked": row.revoked_at is not None,
            }
        )
    return result


def revoke_grant(db: Session, viewer: User, grant_id: str) -> dict:
    grant = db.get(RecordGrant, grant_id)
    if not grant or grant.owner_id != viewer.id:
        raise ApiError(403, "无权撤销该授权")
    grant.revoked_at = utcnow()
    db.commit()
    return {"ok": True}
