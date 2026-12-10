"""AI 会话路由（M7.2.8-A）。

仅做身份、参数与响应封装；业务规则全部在 `services/ai_service.py`。
A 阶段不提供健康上下文，`contextReason` 恒为 `NOT_ENABLED`。
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ok
from app.models import User
from app.schemas.ai import CreateConversationRequest, SendMessageRequest
from app.services import ai_service
from app.services.ai import get_ai_provider

router = APIRouter(tags=["ai"])


@router.post("/ai/conversations")
def post_conversation(
    payload: CreateConversationRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(ai_service.create_conversation(db, user, payload))


@router.get("/ai/conversations")
def get_conversations(
    status: str = Query(default="ACTIVE"),
    limit: int = Query(default=0, ge=0, le=50),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(ai_service.list_conversations(db, user, status, limit))


@router.get("/ai/conversations/{conversation_id}")
def get_conversation(
    conversation_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(ai_service.get_conversation(db, user, conversation_id))


@router.get("/ai/conversations/{conversation_id}/messages")
def get_messages(
    conversation_id: str,
    before: str = Query(default=""),
    limit: int = Query(default=0, ge=0, le=50),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(ai_service.list_messages(db, user, conversation_id, before, limit))


@router.post("/ai/conversations/{conversation_id}/messages")
def post_message(
    conversation_id: str,
    payload: SendMessageRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    provider=Depends(get_ai_provider),
) -> dict:
    return ok(ai_service.send_message(db, user, conversation_id, payload, provider))


@router.post("/ai/conversations/{conversation_id}/archive")
def archive_conversation(
    conversation_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(ai_service.archive_conversation(db, user, conversation_id))


@router.delete("/ai/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(ai_service.delete_conversation(db, user, conversation_id))
