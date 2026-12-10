from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.responses import ApiError
from app.core.ratelimit import check_rate
from app.core.security import utcnow
from app.core import states
from app.models import Guide, Order, User
from app.services.orders import add_order_event
from app.services.provider import optional_approved_guide

# 待服务/服务中：见面地点可修改、可确认、可电话联系
ACTIVE_STATES = (states.ORDER_WAIT_SERVICE, states.ORDER_IN_SERVICE)
EDITABLE_STATES = (
    states.ORDER_WAIT_PROVIDER,
    states.ORDER_WAIT_PAYMENT,
    states.ORDER_WAIT_SERVICE,
    states.ORDER_IN_SERVICE,
)


def _viewer_role(db: Session, order: Order, viewer: User) -> str:
    if viewer.id == order.owner_id:
        return "user"
    if not order.guide_id:
        return ""
    guide = optional_approved_guide(db, viewer)
    if guide and guide.id == order.guide_id:
        return "guide"
    return ""


def _editable_role(db: Session, order: Order, viewer: User) -> str:
    role = _viewer_role(db, order, viewer)
    if not role:
        return ""
    if role == "user" and order.status in EDITABLE_STATES:
        return role
    if role == "guide" and order.status in ACTIVE_STATES:
        return role
    return ""


def update_meeting(
    db: Session, viewer: User, order_id: str, meeting_type: str, detail: str, expected_revision: int
) -> Order:
    order = db.get(Order, order_id)
    if not order:
        raise ApiError(404, "订单不存在")
    role = _editable_role(db, order, viewer)
    if not role:
        raise ApiError(403, "无权修改见面地点或状态不允许")
    check_rate(db, viewer.id, "meeting_update", 20)

    current = order.meeting or {}
    revision = int(current.get("revision") or 0)
    if expected_revision != revision:
        raise ApiError(409, "见面地点已被修改，请刷新后重试")

    normalized = (detail or "").strip()
    if meeting_type == "custom" and not normalized:
        raise ApiError(422, "其他地点必须填写说明")
    if (
        current.get("type") == meeting_type
        and (current.get("detail") or "") == normalized
    ):
        return order

    updated = {
        "type": meeting_type,
        "detail": normalized,
        "revision": revision + 1,
        "confirmedBy": [role],
        "updatedBy": role,
    }
    result = db.execute(
        update(Order)
        .where(Order.id == order_id, Order.status == order.status)
        .values(meeting=updated, updated_at=utcnow())
    )
    if result.rowcount != 1:
        raise ApiError(409, "订单状态已变化，请刷新后重试")
    order = db.get(Order, order_id)
    add_order_event(db, order, "见面地点已更新", viewer.name)
    db.commit()
    return order


def confirm_meeting(db: Session, viewer: User, order_id: str, expected_revision: int) -> Order:
    order = db.get(Order, order_id)
    if not order:
        raise ApiError(404, "订单不存在")
    role = _viewer_role(db, order, viewer)
    if not role or order.status not in ACTIVE_STATES:
        raise ApiError(403, "无权确认见面地点或状态不允许")
    check_rate(db, viewer.id, "meeting_confirm", 20)

    meeting = order.meeting or {}
    if not meeting:
        raise ApiError(409, "订单尚未约定见面地点")
    if int(meeting.get("revision") or 0) != expected_revision:
        raise ApiError(409, "见面地点版本已变化，请刷新后确认")

    confirmed = list(dict.fromkeys(meeting.get("confirmedBy") or []))
    if role in confirmed:
        return order

    confirmed.append(role)
    updated = dict(meeting)
    updated["confirmedBy"] = confirmed
    result = db.execute(
        update(Order)
        .where(Order.id == order_id, Order.status == order.status)
        .values(meeting=updated, updated_at=utcnow())
    )
    if result.rowcount != 1:
        raise ApiError(409, "订单状态已变化，请刷新后重试")
    order = db.get(Order, order_id)
    add_order_event(db, order, "已确认见面地点", viewer.name)
    db.commit()
    return order


def get_contact(db: Session, viewer: User, order_id: str) -> dict:
    order = db.get(Order, order_id)
    if not order:
        raise ApiError(404, "订单不存在")
    role = _viewer_role(db, order, viewer)
    if not role:
        raise ApiError(403, "无权获取订单联系电话")
    if not order.guide_id or order.status not in ACTIVE_STATES:
        raise ApiError(409, "订单尚未接单或已结束，无法获取电话")
    guide = db.get(Guide, order.guide_id)
    if not guide or guide.review_status != "approved":
        raise ApiError(403, "陪诊师资格已失效")
    check_rate(db, viewer.id, "order_contact", 30)

    if role == "user":
        other_id = guide.user_id
        other_role = "guide"
    else:
        other_id = order.owner_id
        other_role = "user"
    other = db.get(User, other_id) if other_id else None
    if not other or not other.phone_verified or not other.phone_number:
        raise ApiError(409, "对方暂无可用号码，请通过消息沟通")

    return {
        "role": other_role,
        "name": other.name,
        "maskedPhone": other.masked_phone,
        "phoneNumber": other.phone_number,
    }
