from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ok
from app.core.serialize import serialize_reminder
from app.models import User
from app.schemas.reminders import CreateReminderRequest
from app.services.reminders import create_reminder, list_reminders, toggle_reminder

router = APIRouter(tags=["reminders"])


@router.get("/reminders")
def get_reminders(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    return ok([serialize_reminder(item) for item in list_reminders(db, user)])


@router.post("/reminders")
def post_reminder(
    payload: CreateReminderRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(serialize_reminder(
        create_reminder(db, user, payload.title, payload.content, payload.remind_at)
    ))


@router.post("/reminders/{reminder_id}/complete")
def post_complete(
    reminder_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(serialize_reminder(toggle_reminder(db, user, reminder_id)))
