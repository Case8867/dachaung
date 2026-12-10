from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ok
from app.models import User
from app.services.messages import list_messages, mark_all_read, mark_read, unread_count

router = APIRouter(tags=["messages"])


@router.get("/messages")
def get_messages(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    return ok(list_messages(db, user))


@router.get("/messages/unread-count")
def get_unread_count(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    return ok(unread_count(db, user))


@router.post("/messages/read-all")
def post_read_all(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    return ok(mark_all_read(db, user))


@router.post("/messages/{message_id}/read")
def post_read(
    message_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(mark_read(db, user, message_id))
