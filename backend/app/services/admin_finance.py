"""财务与系统管理（手册 §16、§23）。

财务只读流水 + 既有退款/结算能力；系统管理负责员工岗位与只读配置展示。
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.responses import ApiError
from app.models import PaymentOrder, Refund, User
from app.models.admin import STAFF_ADMIN, STAFF_ROLES

SETTLEMENT_STATUSES = ("INITIATED", "SETTLED", "CANCELLED")


def _page(limit, offset):
    return max(1, min(int(limit or 50), 200)), max(0, int(offset or 0))


def list_payments(
    db: Session, order_id: str = "", status: str = "", limit: int = 50, offset: int = 0
) -> dict:
    size, skip = _page(limit, offset)
    stmt = select(PaymentOrder).order_by(PaymentOrder.created_at.desc())
    if order_id:
        stmt = stmt.where(PaymentOrder.order_id == order_id)
    if status:
        stmt = stmt.where(PaymentOrder.status == status)
    rows = db.scalars(stmt.limit(size).offset(skip)).all()
    return {
        "items": [
            {
                "id": row.id,
                "orderId": row.order_id,
                "payerUserId": row.payer_user_id,
                "paymentType": row.payment_type,
                "amountCents": row.amount_cents,
                "status": row.status,
                "channel": row.channel,
                "merchantTradeNo": row.merchant_trade_no,
                "paidAt": row.paid_at.isoformat() + "Z" if row.paid_at else None,
                "createdAt": row.created_at.isoformat() + "Z",
            }
            for row in rows
        ],
        "limit": size,
        "offset": skip,
    }


def list_refunds(
    db: Session, order_id: str = "", status: str = "", limit: int = 50, offset: int = 0
) -> dict:
    size, skip = _page(limit, offset)
    stmt = select(Refund).order_by(Refund.created_at.desc())
    if order_id:
        stmt = stmt.where(Refund.order_id == order_id)
    if status:
        stmt = stmt.where(Refund.status == status)
    rows = db.scalars(stmt.limit(size).offset(skip)).all()
    return {
        "items": [
            {
                "id": row.id,
                "orderId": row.order_id,
                "paymentId": row.payment_id,
                "amountCents": row.amount_cents,
                "reason": row.reason,
                "status": row.status,
                "channelRefundNo": row.channel_refund_no,
                "createdAt": row.created_at.isoformat() + "Z",
            }
            for row in rows
        ],
        "limit": size,
        "offset": skip,
    }


def list_staff(db: Session, keyword: str = "") -> list[dict]:
    stmt = select(User).where(User.staff_role != "").order_by(User.updated_at.desc())
    if keyword:
        stmt = stmt.where(User.name.like(f"%{keyword.strip()}%"))
    rows = db.scalars(stmt).all()
    return [
        {
            "id": row.id,
            "name": row.name,
            "maskedPhone": row.masked_phone,
            "staffRole": row.staff_role,
            "role": row.role,
            "createdAt": row.created_at.isoformat() + "Z",
        }
        for row in rows
    ]


def set_staff_role(db: Session, viewer: User, user_id: str, payload: dict) -> dict:
    if viewer.staff_role != STAFF_ADMIN:
        raise ApiError(403, "仅管理员可调整员工岗位")
    if user_id == viewer.id:
        raise ApiError(422, "不能修改自己的岗位")
    target = db.get(User, user_id)
    if target is None:
        raise ApiError(404, "账号不存在")
    role = str(payload.get("staffRole") or "").strip().lower()
    if role in ("", "none"):
        target.staff_role = ""
        db.commit()
        return {"id": target.id, "staffRole": ""}
    if role not in STAFF_ROLES:
        raise ApiError(422, "岗位无效")
    target.staff_role = role
    db.commit()
    return {"id": target.id, "staffRole": target.staff_role}


def system_info() -> dict:
    settings = get_settings()
    return {
        "appEnv": settings.app_env,
        "paymentChannel": settings.payment_channel,
        "orderPayWindowMinutes": settings.order_pay_window_minutes,
        "familyPayRequestMinutes": settings.family_pay_request_minutes,
        "completionConfirmHours": settings.completion_confirm_hours,
        "inviteTtlMinutes": settings.invite_ttl_minutes,
        "rematchWaitMinutes": settings.rematch_wait_minutes,
        "jobTickSeconds": settings.job_tick_seconds,
        "settlementStatuses": list(SETTLEMENT_STATUSES),
    }
