"""AI 会话路由（M7.2.8-A）。

仅做身份、参数与响应封装；业务规则全部在 `services/ai_service.py`。
A 阶段不提供健康上下文，`contextReason` 恒为 `NOT_ENABLED`。
"""

import json
from typing import Iterator

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ApiError, ok
from app.models import User
from app.schemas.ai import CreateConversationRequest, SendMessageRequest, UpdateContextRequest
from app.services import ai_service
from app.services.llm import get_provider

router = APIRouter(tags=["ai"])


def sse_frame(event: dict) -> str:
    """把事件 dict 编码为 SSE 帧（紧凑 JSON，避免换行污染帧）。"""
    return (
        f"event: {event.get('type', 'message')}\ndata: "
        f"{json.dumps(event, ensure_ascii=False, separators=(',', ':'))}\n\n"
    )


def sse_event_stream(events) -> Iterator[str]:
    """SSE 响应包装层：异常统一转 error 事件；finally 主动关闭内层服务生成器。

    幂等关闭且不捕获 GeneratorExit，保证客户端断开能传播到服务层完成 INTERRUPTED
    清理与锁释放。提取为模块级函数以便断连测试直接覆盖真实路由包装逻辑。
    """
    try:
        try:
            for event in events:
                if not isinstance(event, dict):
                    continue
                yield sse_frame(event)
        except ApiError as exc:
            yield sse_frame(
                {
                    "type": "error",
                    "errorClass": "API_ERROR",
                    "status": exc.status_code,
                    "message": exc.message,
                }
            )
        except Exception:  # noqa: BLE001 - 不泄漏上游异常/密钥/正文
            yield sse_frame(
                {
                    "type": "error",
                    "errorClass": "UPSTREAM_ERROR",
                    "status": 500,
                    "message": "AI 服务调用失败",
                }
            )
    finally:
        events.close()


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
    provider=Depends(get_provider),
) -> dict:
    return ok(ai_service.send_message(db, user, conversation_id, payload, provider))


@router.post("/ai/conversations/{conversation_id}/messages/stream")
def post_message_stream(
    conversation_id: str,
    payload: SendMessageRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    provider=Depends(get_provider),
):
    """SSE 流式发消息：meta/start/delta/done/error 事件（M7.2.8-C-4）。"""
    # 权限/内容校验必须在响应开始前完成，否则 SSE 流已启动无法回 403/422
    ai_service._validate_stream_request(db, user, conversation_id, payload)
    events = ai_service.stream_message_events(db, user, conversation_id, payload, provider)

    return StreamingResponse(
        sse_event_stream(events),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.patch("/ai/conversations/{conversation_id}/context")
def patch_context(
    conversation_id: str,
    payload: UpdateContextRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """显式开关会话健康上下文；开启需 AI 专属授权。"""
    return ok(ai_service.set_context_enabled(db, user, conversation_id, payload.enabled))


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
