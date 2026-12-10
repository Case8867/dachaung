import secrets

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.responses import ApiError
from app.core.timeutil import parse_local_datetime
from app.models import Reminder, User


def list_reminders(db: Session, viewer: User) -> list[Reminder]:
    if viewer.role != "user":
        raise ApiError(403, "仅普通用户可访问就医提醒")
    return list(
        db.scalars(
            select(Reminder)
            .where(Reminder.owner_id == viewer.id)
            .order_by(Reminder.created_at.desc())
        ).all()
    )


def create_reminder(db: Session, viewer: User, title: str, content: str, remind_at: str) -> Reminder:
    if viewer.role != "user":
        raise ApiError(403, "仅普通用户可创建就医提醒")
    reminder = Reminder(
        id="rem_" + secrets.token_hex(10),
        owner_id=viewer.id,
        title=title.strip(),
        content=content.strip(),
        remind_at=parse_local_datetime(remind_at),
        done=False,
    )
    if not reminder.title or not reminder.content:
        raise ApiError(422, "标题和内容不能为空")
    db.add(reminder)
    db.commit()
    return reminder


def toggle_reminder(db: Session, viewer: User, reminder_id: str) -> Reminder:
    if viewer.role != "user":
        raise ApiError(403, "仅普通用户可修改就医提醒")
    reminder = db.get(Reminder, reminder_id)
    if not reminder or reminder.owner_id != viewer.id:
        raise ApiError(404, "提醒不存在")
    new_done = not reminder.done
    result = db.execute(
        update(Reminder)
        .where(Reminder.id == reminder_id, Reminder.owner_id == viewer.id, Reminder.done == reminder.done)
        .values(done=new_done)
    )
    if result.rowcount != 1:
        raise ApiError(409, "提醒状态已变化，请刷新后重试")
    reminder.done = new_done
    db.commit()
    return reminder
