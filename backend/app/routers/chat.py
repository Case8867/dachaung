from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ok
from app.core.serialize import serialize_chat_message, serialize_conversation
from app.models import User
from app.schemas.chat import SendMessageRequest
from app.services.chat import list_conversations, list_messages, send_message

router = APIRouter(tags=["chat"])


@router.get("/conversations")
def get_conversations(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict:
    orders = list_conversations(db, user)
    return ok([serialize_conversation(order, user) for order in orders])


@router.get("/orders/{order_id}/chat")
def get_chat(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    messages = list_messages(db, order_id, user)
    return ok([serialize_chat_message(message, user.id) for message in messages])


@router.post("/orders/{order_id}/chat")
def post_chat(
    order_id: str,
    payload: SendMessageRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    message = send_message(db, user, order_id, payload.content, payload.client_id)
    return ok(serialize_chat_message(message, user.id))
