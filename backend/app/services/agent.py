from sqlalchemy.orm import Session

from app.core.responses import ApiError
from app.core.ratelimit import check_rate
from app.core.security import utf16_length
from app.models import User
from app.schemas.agent import AgentRequest
from app.services.ai_prompts import SYSTEM_PROMPT
from app.services.llm import LLMError, LLMProvider


def validate_messages(messages: list) -> list[dict]:
    if not 1 <= len(messages) <= 20:
        raise ApiError(422, "消息条数须在 1 至 20 条之间")
    if messages[-1].role != "user":
        raise ApiError(422, "最后一条消息必须来自用户")

    total_bytes = 0
    result = []
    for message in messages:
        role = message.role
        content = message.content
        if role not in ("user", "assistant"):
            raise ApiError(422, "不支持的消息角色")
        if not content.strip():
            raise ApiError(422, "消息内容不能为空")
        length = utf16_length(content)
        limit = 1000 if role == "user" else 16000
        if length > limit:
            raise ApiError(422, "消息内容过长")
        total_bytes += len(content.encode("utf-8"))
        result.append({"role": role, "content": content})
    if total_bytes > 55000:
        raise ApiError(413, "对话内容超过长度限制")
    return result


def agent_reply(db: Session, viewer: User, payload: AgentRequest, provider: LLMProvider) -> dict:
    check_rate(db, viewer.id, "agent_reply", 10)
    messages = validate_messages(payload.messages)
    upstream_messages = [{"role": "system", "content": SYSTEM_PROMPT}, *messages]
    try:
        reply = provider.complete(upstream_messages)
    except LLMError as exc:
        message = str(exc)
        if "未配置" in message:
            raise ApiError(503, "AI 服务暂未配置") from exc
        raise ApiError(502, "AI 服务调用失败") from exc
    except Exception as exc:
        raise ApiError(502, "AI 服务调用失败") from exc

    if utf16_length(reply) > 16000:
        raise ApiError(502, "AI 回复过长")
    return {"reply": reply, "demo": False}
