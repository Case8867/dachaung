from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ok
from app.core.serialize import serialize_order
from app.models import User
from app.schemas.meeting import ConfirmMeetingRequest, UpdateMeetingRequest
from app.services.meeting import confirm_meeting, get_contact, update_meeting

router = APIRouter(tags=["meeting"])


@router.put("/orders/{order_id}/meeting")
def put_meeting(
    order_id: str,
    payload: UpdateMeetingRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = update_meeting(
        db, user, order_id, payload.type, payload.detail, payload.expected_revision
    )
    return ok(serialize_order(order, user, db))


@router.post("/orders/{order_id}/meeting/confirm")
def post_confirm_meeting(
    order_id: str,
    payload: ConfirmMeetingRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = confirm_meeting(db, user, order_id, payload.expected_revision)
    return ok(serialize_order(order, user, db))


@router.get("/orders/{order_id}/contact")
def get_order_contact(
    order_id: str,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return ok(get_contact(db, user, order_id))
