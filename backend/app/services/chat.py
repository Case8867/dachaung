from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import states
from app.core.responses import ApiError
from app.core.ratelimit import check_rate
from app.core.security import new_id, utcnow
from app.models import ChatMessage, Order, User
from app.services.provider import optional_approved_guide


def is_participant(db: Session, order: Order, viewer: User) -> bool:
    if viewer.id == order.owner_id:
        return True
    if not order.guide_id:
        return False
    guide = optional_approved_guide(db, viewer)
    return bool(guide and guide.id == order.guide_id)


def list_conversations(db: Session, viewer: User) -> list[Order]:
    if viewer.role == "user":
        stmt = select(Order).where(Order.owner_id == viewer.id, Order.guide_id != "")
    elif viewer.role == "guide":
        stmt = select(Order).where(Order.guide_id == viewer.guide_id, Order.guide_id != "")
    else:
        raise ApiError(403, "角色不允许")
    return list(db.scalars(stmt.order_by(Order.created_at.desc())).all())


def chat_order(db: Session, order_id: str, viewer: User) -> Order:
    order = db.get(Order, order_id)
    if not order:
        raise ApiError(404, "订单不存在")
    if not is_participant(db, order, viewer):
        raise ApiError(403, "无权访问该订单会话")
    if not order.guide_id:
        raise ApiError(409, "订单尚未分配陪诊师")
    return order


def list_messages(db: Session, order_id: str, viewer: User) -> list[ChatMessage]:
    chat_order(db, order_id, viewer)
    rows = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.order_id == order_id)
        .order_by(ChatMessage.created_at.desc())
        .limit(200)
    ).all()
    return sorted(rows, key=lambda message: (message.created_at, message.id))


def send_message(
    db: Session, viewer: User, order_id: str, content: str, client_id: str
) -> ChatMessage:
    order = chat_order(db, order_id, viewer)
    if order.status in (states.ORDER_COMPLETED, states.ORDER_CANCELLED):
        raise ApiError(409, "订单已结束，聊天只读")
    text = (content or "").strip()
    if not text:
        raise ApiError(422, "消息内容不能为空")
    if not client_id or len(client_id) > 100:
        raise ApiError(422, "clientId 无效")
    check_rate(db, viewer.id, "chat_send", 60)

    existing = db.scalar(
        select(ChatMessage).where(
            ChatMessage.order_id == order_id,
            ChatMessage.sender_id == viewer.id,
            ChatMessage.client_id == client_id,
        )
    )
    if existing:
        return existing

    message = ChatMessage(
        id=new_id("msg"),
        order_id=order_id,
        sender_id=viewer.id,
        sender_name=viewer.name,
        client_id=client_id,
        content=text,
        created_at=utcnow(),
    )
    db.add(message)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(ChatMessage).where(
                ChatMessage.order_id == order_id,
                ChatMessage.sender_id == viewer.id,
                ChatMessage.client_id == client_id,
            )
        )
        if existing:
            return existing
        raise ApiError(409, "消息写入冲突，请重试")
    return message
