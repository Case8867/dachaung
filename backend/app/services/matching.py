"""指定陪诊师邀请（手册 §8.2、§21.1）。

流程：用户下单时选择"指定我信任的陪诊师" → 订单保留 `guide_id` 并生成限时邀请 →
陪诊师接受 → 走正常的"接单"流程进入待支付；拒绝或超时则清空 `guide_id` 转抢单广场。
邀请有效期属于【待配置】，未配置时不开放该功能。
"""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import states
from app.core.config import get_settings
from app.core.responses import ApiError
from app.core.security import new_id, utcnow
from app.models import Order, OrderEvent, ProviderInvitation
from app.services.orders import accept_order


def invitations_enabled() -> bool:
    return bool(get_settings().invite_ttl_minutes)


def create_invitation(db: Session, order: Order, provider_id: str) -> ProviderInvitation:
    minutes = get_settings().invite_ttl_minutes
    if not minutes:
        raise ApiError(409, "指定陪诊师暂未开放（未配置邀请有效期）")
    existing = db.scalar(
        select(ProviderInvitation).where(
            ProviderInvitation.order_id == order.id,
            ProviderInvitation.provider_id == provider_id,
            ProviderInvitation.status == states.INVITATION_INVITED,
        )
    )
    if existing is not None:
        return existing
    invitation = ProviderInvitation(
        id=new_id("invite"),
        order_id=order.id,
        provider_id=provider_id,
        status=states.INVITATION_INVITED,
        expires_at=utcnow() + timedelta(minutes=minutes),
    )
    db.add(invitation)
    db.commit()
    return invitation


def serialize_invitation(db: Session, invitation: ProviderInvitation) -> dict:
    order = db.get(Order, invitation.order_id)
    return {
        "id": invitation.id,
        "orderId": invitation.order_id,
        "status": invitation.status,
        "expiresAt": invitation.expires_at.isoformat() + "Z",
        "hospital": order.hospital if order else "",
        "department": order.department if order else "",
        "visitAt": order.visit_at.isoformat() + "Z" if order else None,
        "amountCents": order.amount_cents if order else 0,
        "patientName": order.patient_name if order else "",
    }


def list_invitations(db: Session, viewer) -> list[dict]:
    if viewer.role != "guide" or not viewer.guide_id:
        raise ApiError(403, "仅陪诊师可查看指定邀请")
    rows = db.scalars(
        select(ProviderInvitation)
        .where(ProviderInvitation.provider_id == viewer.guide_id)
        .order_by(ProviderInvitation.created_at.desc())
    ).all()
    return [serialize_invitation(db, row) for row in rows]


def _own_invitation(db: Session, viewer, invitation_id: str) -> ProviderInvitation:
    invitation = db.get(ProviderInvitation, invitation_id)
    if invitation is None:
        raise ApiError(404, "邀请不存在")
    if viewer.role != "guide" or invitation.provider_id != viewer.guide_id:
        raise ApiError(403, "无权处理该邀请")
    return invitation


def accept_invitation(db: Session, viewer, invitation_id: str) -> Order:
    invitation = _own_invitation(db, viewer, invitation_id)
    if invitation.status != states.INVITATION_INVITED:
        raise ApiError(409, "邀请已失效")
    if invitation.expires_at <= utcnow():
        invitation.status = states.INVITATION_EXPIRED
        db.commit()
        raise ApiError(409, "邀请已超时")
    order = accept_order(db, viewer, invitation.order_id)
    invitation.status = states.INVITATION_ACCEPTED
    invitation.responded_at = utcnow()
    db.commit()
    return order


def reject_invitation(db: Session, viewer, invitation_id: str) -> Order:
    invitation = _own_invitation(db, viewer, invitation_id)
    if invitation.status != states.INVITATION_INVITED:
        raise ApiError(409, "邀请已失效")
    invitation.status = states.INVITATION_REJECTED
    invitation.responded_at = utcnow()
    order = db.get(Order, invitation.order_id)
    if order is not None and order.status == states.ORDER_WAIT_PROVIDER:
        order.guide_id = ""
        order.guide_name = ""
        order.provider_pick_mode = "platform"
        db.add(
            OrderEvent(
                id=new_id("event"),
                order_id=order.id,
                title="陪诊师已拒绝邀请，转入抢单广场",
                by_name="系统",
                event_type="invitation_rejected",
                source="system",
            )
        )
    db.commit()
    return order


def cancel_pending_invitations(db: Session, order_id: str, reason: str = "") -> int:
    """订单取消/终止替换时，关闭所有仍待处理的指定邀请，防止继续分配。"""
    rows = db.scalars(
        select(ProviderInvitation).where(
            ProviderInvitation.order_id == order_id,
            ProviderInvitation.status == states.INVITATION_INVITED,
        )
    ).all()
    for invitation in rows:
        invitation.status = states.INVITATION_CANCELLED
        invitation.responded_at = utcnow()
    if rows:
        db.add(
            OrderEvent(
                id=new_id("event"),
                order_id=order_id,
                title="订单已取消，待处理邀请已关闭",
                by_name="系统",
                event_type="invitations_cancelled",
                source="system",
                payload_json={"reason": reason or "", "count": len(rows)},
            )
        )
    return len(rows)


def expire_invitations(db: Session, now=None) -> int:
    moment = now or utcnow()
    rows = db.scalars(
        select(ProviderInvitation).where(
            ProviderInvitation.status == states.INVITATION_INVITED,
            ProviderInvitation.expires_at <= moment,
        )
    ).all()
    for invitation in rows:
        invitation.status = states.INVITATION_EXPIRED
        order = db.get(Order, invitation.order_id)
        if order is not None and order.status == states.ORDER_WAIT_PROVIDER:
            order.guide_id = ""
            order.guide_name = ""
            order.provider_pick_mode = "platform"
            db.add(
                OrderEvent(
                    id=new_id("event"),
                    order_id=order.id,
                    title="指定邀请超时，订单转入抢单广场",
                    by_name="系统",
                    event_type="invitation_expired",
                    source="system",
                )
            )
    if rows:
        db.commit()
    return len(rows)
