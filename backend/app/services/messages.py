from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.responses import ApiError
from app.models import Message, User


def list_messages(db: Session, viewer: User) -> list[dict]:
    rows = db.scalars(
        select(Message)
        .where(Message.recipient_id == viewer.id)
        .order_by(Message.created_at.desc())
    ).all()
    return [
        {
            "id": row.id,
            "title": row.title,
            "content": row.content,
            "target": row.target,
            "read": row.read,
        }
        for row in rows
    ]


def mark_read(db: Session, viewer: User, message_id: str) -> dict:
    message = db.get(Message, message_id)
    if not message or message.recipient_id != viewer.id:
        raise ApiError(404, "消息不存在")
    message.read = True
    db.commit()
    return {"ok": True}


def mark_all_read(db: Session, viewer: User) -> dict:
    db.execute(
        update(Message).where(Message.recipient_id == viewer.id).values(read=True)
    )
    db.commit()
    return {"ok": True}


def unread_count(db: Session, viewer: User) -> dict:
    count = db.scalar(
        select(func.count(Message.id)).where(
            Message.recipient_id == viewer.id, Message.read.is_(False)
        )
    )
    return {"count": count or 0}
