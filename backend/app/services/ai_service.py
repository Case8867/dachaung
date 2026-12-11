"""AI 助手会话服务（M7.2.8-A）。

本阶段边界：
- 只做会话/消息持久化、多轮上下文、幂等与状态管理；
- **不读取任何健康资料**（病历/用药/日报/风险），`useContext` 一律忽略并回 `NOT_ENABLED`；
- 家属 AI 授权链路在 B 阶段实现，A 阶段对非本人/非代建档者返回 403。
"""

from __future__ import annotations

import json
import secrets
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import locks
from app.core.access import ai_profile_access, require_ai_profile_read
from app.core.ratelimit import check_rate
from app.core.responses import ApiError
from app.core.security import utcnow, utf16_length
from app.models import AiConversation, AiMessage, PatientProfile, User
from app.models.ai import (
    CONV_ACTIVE,
    CONV_ARCHIVED,
    CONV_DELETED,
    CONTEXT_REASON_NOT_ENABLED,
    MSG_ASSISTANT,
    MSG_COMPLETED,
    MSG_FAILED,
    MSG_INTERRUPTED,
    MSG_USER,
)
from app.models.patient import PROFILE_ACTIVE
from app.services.ai_context import build_ai_context, format_context_for_model
from app.services.ai_prompts import SYSTEM_PROMPT
from app.services.llm import (
    AiCallError,
    EMPTY_REPLY,
    LLMProvider,
    complete_once,
    error_http,
    normalize_error,
    stream_once,
)
from app.services.patients import resolve_patient

MAX_CONTEXT_MESSAGES = 20
MAX_CONTEXT_BYTES = 55000
MAX_USER_CHARS = 1000
MAX_REPLY_CHARS = 16000
DEFAULT_LIST_LIMIT = 50


def _new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(9)}"


def _iso(value) -> str | None:
    return value.isoformat() + "Z" if value else None


# --------------------------------------------------------------------------
# 就诊人范围（A 阶段：仅本人与本人代建的档案）
# --------------------------------------------------------------------------


def _scope_patient(db: Session, viewer: User, patient_ref: str) -> PatientProfile:
    """解析并校验当前账号能否把会话绑定到该就诊人（L1：绑定会话，不含数据读取）。

    放行三种关系：
    - 本人档案（`self_user_id == viewer.id`）；
    - 本人代建的档案（`owner_user_id == viewer.id`）——可围绕其聊天；
    - 持有效 `FAMILY_AI_PROFILE_READ` 且双向绑定有效的家属（M7.2.8-B）。

    陪诊师/管理员不属于以上任一关系，自然被拒绝。
    """
    profile = resolve_patient(db, viewer, patient_ref)
    if profile.status != PROFILE_ACTIVE:
        raise ApiError(409, "该就诊人档案待确认，暂不可用")
    if profile.self_user_id == viewer.id or profile.owner_user_id == viewer.id:
        return profile
    if ai_profile_access(db, viewer, profile.id):
        return profile
    raise ApiError(403, "AI 会话暂仅支持本人、本人代建的档案及已授权的家属")


def _patient_accessible(db: Session, viewer: User, patient_id: str) -> bool:
    """非抛异常的患者范围判定，供列表过滤使用。"""
    if not patient_id:
        return False
    try:
        _scope_patient(db, viewer, patient_id)
        return True
    except ApiError:
        return False


def _conversation_for(
    db: Session, viewer: User, conversation_id: str, *, allow_archived: bool = False
) -> AiConversation:
    """按归属+患者范围取会话；不区分"不存在"与"他人会话"，避免探测。"""
    conversation = db.get(AiConversation, conversation_id)
    if conversation is None or conversation.user_id != viewer.id:
        raise ApiError(404, "会话不存在")
    if conversation.status == CONV_DELETED:
        raise ApiError(404, "会话不存在")
    if conversation.status == CONV_ARCHIVED and not allow_archived:
        raise ApiError(409, "会话已归档，请新建会话")
    # 每次实时重算患者范围：解绑/换关系后旧会话立即失去访问权
    profile = _scope_patient(db, viewer, conversation.patient_id)
    if profile.id != conversation.patient_id:
        # 会话绑定的就诊人与实际解析结果不一致（脏数据或被改写）
        raise ApiError(409, "患者上下文不一致，请新建会话")
    return conversation


# --------------------------------------------------------------------------
# 序列化
# --------------------------------------------------------------------------


def serialize_conversation(conversation: AiConversation) -> dict:
    return {
        "id": conversation.id,
        "patientId": conversation.patient_id,
        "title": conversation.title,
        "status": conversation.status,
        "contextEnabled": bool(conversation.context_enabled),
        "lastMessageAt": _iso(conversation.last_message_at),
        "createdAt": _iso(conversation.created_at),
        "updatedAt": _iso(conversation.updated_at),
    }


def serialize_message(message: AiMessage) -> dict:
    return {
        "id": message.id,
        "conversationId": message.conversation_id,
        "role": message.role,
        "content": message.content,
        "status": message.status,
        "safetyLabel": message.safety_label,
        "clientMessageId": message.client_message_id,
        "usedContext": bool(message.used_context),
        "errorClass": message.error_class,
        "model": message.model,
        "createdAt": _iso(message.created_at),
    }


# --------------------------------------------------------------------------
# 会话
# --------------------------------------------------------------------------


def create_conversation(db: Session, viewer: User, payload) -> dict:
    profile = _scope_patient(db, viewer, payload.patient_id or "self")
    title = (payload.title or "").strip()[:80]
    moment = utcnow()
    conversation = AiConversation(
        id=_new_id("conv"),
        user_id=viewer.id,
        patient_id=profile.id,
        title=title,
        status=CONV_ACTIVE,
        context_enabled=False,
        context_code="",
        created_at=moment,
        updated_at=moment,
    )
    db.add(conversation)
    db.commit()
    return serialize_conversation(conversation)


def _upstream_with_context(
    db: Session,
    viewer: User,
    conversation: AiConversation,
    messages: list[dict],
    payload,
    model_name: str,
) -> tuple[list[dict], dict]:
    """在服务端历史前注入白名单健康上下文；关闭时保持 NOT_ENABLED 语义。"""
    context = build_ai_context(
        db, viewer, conversation, use_context=bool(getattr(payload, "use_context", False)),
        model=model_name,
    )
    upstream = [{"role": "system", "content": SYSTEM_PROMPT}]
    if context.get("enabled"):
        upstream.append({"role": "system", "content": format_context_for_model(context)})
    upstream.extend(messages[-MAX_CONTEXT_MESSAGES:])
    return upstream, context


def set_context_enabled(db: Session, viewer: User, conversation_id: str, enabled: bool) -> dict:
    """显式开关会话健康上下文；开启前必须通过该患者的 AI 专属授权。"""
    conversation = _conversation_for(db, viewer, conversation_id)
    if enabled:
        require_ai_profile_read(db, viewer, conversation.patient_id)
    conversation.context_enabled = bool(enabled)
    conversation.context_code = "AI_CONTEXT_ON" if enabled else ""
    conversation.updated_at = utcnow()
    db.commit()
    return serialize_conversation(conversation)


def list_conversations(db: Session, viewer: User, status: str = CONV_ACTIVE, limit: int = 0) -> list[dict]:
    status = (status or CONV_ACTIVE).upper()
    if status not in (CONV_ACTIVE, CONV_ARCHIVED):
        raise ApiError(422, "status 只能是 ACTIVE 或 ARCHIVED")
    size = min(limit or DEFAULT_LIST_LIMIT, DEFAULT_LIST_LIMIT)
    rows = db.scalars(
        select(AiConversation)
        .where(
            AiConversation.user_id == viewer.id,
            AiConversation.status == status,
        )
        .order_by(AiConversation.last_message_at.desc(), AiConversation.created_at.desc())
        .limit(size)
    ).all()
    # 列表返回前重新校验患者范围：档案失效/不再属于允许范围的不返回
    result: list[dict] = []
    for row in rows:
        if _patient_accessible(db, viewer, row.patient_id):
            result.append(serialize_conversation(row))
    return result


def get_conversation(db: Session, viewer: User, conversation_id: str) -> dict:
    conversation = _conversation_for(db, viewer, conversation_id, allow_archived=True)
    return serialize_conversation(conversation)


def archive_conversation(db: Session, viewer: User, conversation_id: str) -> dict:
    conversation = _conversation_for(db, viewer, conversation_id, allow_archived=True)
    if conversation.status == CONV_ACTIVE:
        conversation.status = CONV_ARCHIVED
        conversation.archived_at = utcnow()
        db.commit()
    return serialize_conversation(conversation)


def delete_conversation(db: Session, viewer: User, conversation_id: str) -> dict:
    """软删除：不物理删除，保留审计溯源；列表不再返回。"""
    conversation = _conversation_for(db, viewer, conversation_id, allow_archived=True)
    if conversation.status != CONV_DELETED:
        conversation.status = CONV_DELETED
        conversation.archived_at = conversation.archived_at or utcnow()
        db.commit()
    return {"id": conversation.id, "status": conversation.status}


# --------------------------------------------------------------------------
# 消息
# --------------------------------------------------------------------------


def list_messages(
    db: Session, viewer: User, conversation_id: str, before_id: str = "", limit: int = 0
) -> list[dict]:
    conversation = _conversation_for(db, viewer, conversation_id, allow_archived=True)
    size = min(limit or DEFAULT_LIST_LIMIT, DEFAULT_LIST_LIMIT)
    stmt = select(AiMessage).where(AiMessage.conversation_id == conversation.id)
    if before_id:
        anchor = db.get(AiMessage, before_id)
        if anchor is None or anchor.conversation_id != conversation.id:
            raise ApiError(422, "before 参数无效")
        stmt = stmt.where(AiMessage.created_at < anchor.created_at)
    rows = db.scalars(stmt.order_by(AiMessage.created_at.desc()).limit(size)).all()
    return [serialize_message(row) for row in reversed(rows)]


def _history_for_upstream(db: Session, conversation_id: str) -> list[dict]:
    """服务端自行构建多轮上下文，不信任客户端上传的历史。"""
    rows = db.scalars(
        select(AiMessage)
        .where(
            AiMessage.conversation_id == conversation_id,
            AiMessage.role.in_((MSG_USER, MSG_ASSISTANT)),
            AiMessage.status.in_((MSG_COMPLETED,)),
        )
        .order_by(AiMessage.created_at.desc())
        .limit(MAX_CONTEXT_MESSAGES * 3)
    ).all()
    picked: list[dict] = []
    total = 0
    for row in rows:
        content = (row.content or "").strip()
        if not content:
            continue
        cost = len(content.encode("utf-8"))
        if total + cost > MAX_CONTEXT_BYTES:
            break
        picked.append({"role": row.role, "content": content})
        total += cost
        if len(picked) >= MAX_CONTEXT_MESSAGES:
            break
    return list(reversed(picked))


def _replay(db: Session, conversation: AiConversation, user_message: AiMessage) -> dict:
    """幂等返回：已有同一 clientMessageId 的消息时，不再调用模型。"""
    assistant = db.scalar(
        select(AiMessage)
        .where(
            AiMessage.conversation_id == conversation.id,
            AiMessage.role == MSG_ASSISTANT,
            AiMessage.created_at >= user_message.created_at,
            AiMessage.id != user_message.id,
        )
        .order_by(AiMessage.created_at.asc())
        .limit(1)
    )
    return {
        "userMessage": serialize_message(user_message),
        "assistantMessage": serialize_message(assistant) if assistant else None,
        "usedContext": False,
        "contextRefs": [],
        "contextReason": CONTEXT_REASON_NOT_ENABLED,
        "replayed": True,
        "model": _safe_model_text(assistant.model) if assistant else "",
    }


def _safe_model_text(raw: str) -> str:
    """严格白名单校验模型标识（不安全即返回空串，不抛异常）。

    仅允许 A-Z a-z 0-9 . _ - / :；拒绝空格/中文/控制字符/URL/密钥特征，
    以及首尾危险分隔符与连续分隔符。
    """
    if not isinstance(raw, str):
        return ""
    cleaned = raw.strip()
    if not cleaned or len(cleaned) > 64:
        return ""
    allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-/:")
    if any(ch not in allowed for ch in cleaned):
        return ""
    lower = cleaned.lower()
    if "://" in cleaned or "sk-" in lower or "bearer" in lower:
        return ""
    if cleaned[0] in "-/:._" or cleaned[-1] in "-/:._":
        return ""
    sep = "-/:._"
    if any(a in sep and b in sep for a, b in zip(cleaned, cleaned[1:])):
        return ""
    return cleaned


def _safe_model_name(provider: LLMProvider) -> str:
    """从 Provider 提取可安全持久化的模型标识；配置未解析出模型时允许为空。"""
    return _safe_model_text(getattr(provider, "model", ""))


def _record_failure(
    db: Session,
    conversation: AiConversation,
    error_class: str,
    duration_ms: int,
    model: str = "",
) -> AiMessage:
    """失败也落一条 FAILED 消息（content 为空），记录本次尝试的模型标识。"""
    moment = utcnow()
    message = AiMessage(
        id=_new_id("aimsg"),
        conversation_id=conversation.id,
        role=MSG_ASSISTANT,
        content="",
        status=MSG_FAILED,
        client_message_id="srv_" + _new_id("m"),
        used_context=False,
        error_class=error_class,
        model=_safe_model_text(model),
        duration_ms=duration_ms,
        created_at=moment,
    )
    db.add(message)
    conversation.last_message_at = moment
    conversation.updated_at = moment
    db.commit()
    return message


def send_message(
    db: Session,
    viewer: User,
    conversation_id: str,
    payload,
    provider: LLMProvider,
) -> dict:
    conversation = _conversation_for(db, viewer, conversation_id)
    content = (payload.content or "").strip()
    if not content:
        raise ApiError(422, "消息内容不能为空")
    if utf16_length(content) > MAX_USER_CHARS:
        raise ApiError(422, "消息内容不能超过 1000 字")

    # 请求健康上下文时，先做 AI 专属授权校验（B 阶段）。
    # 通过后仍不注入任何资料，返回 NOT_ENABLED；不通过则 403。
    # 代建 owner 走不到这里 —— ai_profile_access 不因 owner 自动放行。
    use_context = bool(getattr(payload, "use_context", False))
    if use_context:
        require_ai_profile_read(db, viewer, conversation.patient_id)

    client_message_id = (payload.client_message_id or "").strip()[:64]
    if client_message_id:
        existing = db.scalar(
            select(AiMessage).where(
                AiMessage.conversation_id == conversation.id,
                AiMessage.client_message_id == client_message_id,
            )
        )
        if existing is not None:
            return _replay(db, conversation, existing)
    else:
        # 服务端补一个幂等键，保证唯一键不会因空串冲突
        client_message_id = "cli_" + secrets.token_hex(9)

    # 同一会话同时只允许一条消息在生成（MySQL 走具名锁，SQLite 进程内互斥）
    with locks.named_lock("ai_conv_" + conversation.id, timeout_seconds=1) as acquired:
        if not acquired:
            raise ApiError(409, "上一条消息仍在生成中，请稍后再试")

        # 锁内再次校验幂等：锁外查询只是快速返回优化，不能作为唯一依据。
        # 并发下两个请求都通过了锁外检查时，先拿到锁的会落库，后拿到锁的在这里命中已存在。
        existing = db.scalar(
            select(AiMessage).where(
                AiMessage.conversation_id == conversation.id,
                AiMessage.client_message_id == client_message_id,
            )
        )
        if existing is not None:
            return _replay(db, conversation, existing)

        check_rate(db, viewer.id, "ai_message", 10)

        moment = utcnow()
        user_message = AiMessage(
            id=_new_id("aimsg"),
            conversation_id=conversation.id,
            role=MSG_USER,
            content=content,
            status=MSG_COMPLETED,
            client_message_id=client_message_id,
            used_context=False,
            created_at=moment,
        )
        db.add(user_message)
        if not conversation.title:
            conversation.title = content[:40]
        conversation.last_message_at = moment
        conversation.updated_at = moment
        db.commit()

        history = _history_for_upstream(db, conversation.id)
        if not history or history[-1]["role"] != MSG_USER:
            history.append({"role": MSG_USER, "content": content})

        # 在调用前提取模型标识：即使上游超时/鉴权失败，仍能记录本次尝试的模型
        model_name = _safe_model_name(provider)
        upstream, context = _upstream_with_context(
            db, viewer, conversation, history, payload, model_name
        )
        context_refs = context.get("refs") or []
        if context.get("enabled"):
            user_message.used_context = True
            user_message.context_refs = context_refs
            db.commit()

        started = time.monotonic()
        try:
            reply = complete_once(upstream, provider=provider)
        except AiCallError as exc:
            status, message = error_http(exc.code)
            _record_failure(
                db, conversation, exc.code, int((time.monotonic() - started) * 1000), model_name
            )
            raise ApiError(status, message) from exc
        except Exception as exc:  # noqa: BLE001 - 兜底归一（自定义 Provider）
            normalized = normalize_error(exc)
            status, message = error_http(normalized.code)
            _record_failure(
                db, conversation, normalized.code, int((time.monotonic() - started) * 1000), model_name
            )
            raise ApiError(status, message) from exc

        duration_ms = int((time.monotonic() - started) * 1000)
        reply = (reply or "").strip()
        if not reply or utf16_length(reply) > MAX_REPLY_CHARS:
            code = EMPTY_REPLY if not reply else "INVALID_RESPONSE"
            _record_failure(db, conversation, code, duration_ms, model_name)
            status, message = error_http(code)
            raise ApiError(status, message)

        assistant = AiMessage(
            id=_new_id("aimsg"),
            conversation_id=conversation.id,
            role=MSG_ASSISTANT,
            content=reply,
            status=MSG_COMPLETED,
            client_message_id="srv_" + _new_id("m"),
            used_context=bool(context.get("enabled")),
            context_refs=context_refs or None,
            model=model_name,
            duration_ms=duration_ms,
            created_at=utcnow(),
        )
        db.add(assistant)
        conversation.last_message_at = assistant.created_at
        conversation.updated_at = assistant.created_at
        db.commit()

    return {
        "userMessage": serialize_message(user_message),
        "assistantMessage": serialize_message(assistant),
        "usedContext": bool(context.get("enabled")),
        "contextRefs": context_refs,
        "contextReason": (
            CONTEXT_REASON_NOT_ENABLED
            if not bool(getattr(payload, "use_context", False))
            else context.get("reason", "NOT_ENABLED")
        ),
        "replayed": False,
        "model": model_name,
    }


# --------------------------------------------------------------------------
# 流式消息（M7.2.8-C-4）
# --------------------------------------------------------------------------


def _validate_stream_request(db: Session, viewer: User, conversation_id: str, payload):
    """流式与非流式共用同一套权限/内容/幂等校验。"""
    conversation = _conversation_for(db, viewer, conversation_id)
    content = (payload.content or "").strip()
    if not content:
        raise ApiError(422, "消息内容不能为空")
    if utf16_length(content) > MAX_USER_CHARS:
        raise ApiError(422, "消息内容不能超过 1000 字")
    if bool(getattr(payload, "use_context", False)):
        require_ai_profile_read(db, viewer, conversation.patient_id)
    client_message_id = (payload.client_message_id or "").strip()[:64]
    if not client_message_id:
        client_message_id = "cli_" + secrets.token_hex(9)
    return conversation, content, client_message_id


def stream_message_events(
    db: Session, viewer: User, conversation_id: str, payload, provider: LLMProvider
):
    """SSE 事件生成器：meta/start/delta/done/error。

    保留 A/B 全部权限、幂等、服务端多轮上下文；断连时把未完成回复落 INTERRUPTED，
    绝不把半截回复标记为 COMPLETED。
    """
    conversation, content, client_message_id = _validate_stream_request(
        db, viewer, conversation_id, payload
    )

    # 锁外快速幂等
    existing = db.scalar(
        select(AiMessage).where(
            AiMessage.conversation_id == conversation.id,
            AiMessage.client_message_id == client_message_id,
        )
    )
    if existing is not None:
        replay = _replay(db, conversation, existing)
        yield {"type": "meta", "replayed": True, "model": replay["model"]}
        yield {"type": "done", "replay": replay}
        return

    with locks.named_lock("ai_conv_" + conversation.id, timeout_seconds=1) as acquired:
        if not acquired:
            # SSE 响应已建立：用 error 事件表达 409，不抛异常逃出生成器
            yield {
                "type": "error",
                "errorClass": "CONVERSATION_BUSY",
                "status": 409,
                "message": "上一条消息仍在生成中，请稍后再试",
            }
            return

        # 锁内二次幂等
        existing = db.scalar(
            select(AiMessage).where(
                AiMessage.conversation_id == conversation.id,
                AiMessage.client_message_id == client_message_id,
            )
        )
        if existing is not None:
            replay = _replay(db, conversation, existing)
            yield {"type": "meta", "replayed": True, "model": replay["model"]}
            yield {"type": "done", "replay": replay}
            return

        try:
            check_rate(db, viewer.id, "ai_message", 10)
        except ApiError as exc:
            # SSE 已建立：限流用 error 事件表达，不逃出生成器
            yield {
                "type": "error",
                "errorClass": "RATE_LIMITED",
                "status": exc.status_code,
                "message": exc.message,
            }
            return

        moment = utcnow()
        user_message = AiMessage(
            id=_new_id("aimsg"),
            conversation_id=conversation.id,
            role=MSG_USER,
            content=content,
            status=MSG_COMPLETED,
            client_message_id=client_message_id,
            used_context=False,
            created_at=moment,
        )
        db.add(user_message)
        if not conversation.title:
            conversation.title = content[:40]
        conversation.last_message_at = moment
        conversation.updated_at = moment
        db.commit()

        history = _history_for_upstream(db, conversation.id)
        if not history or history[-1]["role"] != MSG_USER:
            history.append({"role": MSG_USER, "content": content})
        model_name = _safe_model_name(provider)
        upstream, context = _upstream_with_context(
            db, viewer, conversation, history, payload, model_name
        )
        context_refs = context.get("refs") or []
        if context.get("enabled"):
            user_message.used_context = True
            user_message.context_refs = context_refs
            db.commit()

        # 助手消息先以 PENDING 落库，保证断连时也能定位到未完成记录
        assistant = AiMessage(
            id=_new_id("aimsg"),
            conversation_id=conversation.id,
            role=MSG_ASSISTANT,
            content="",
            status="PENDING",
            client_message_id="srv_" + _new_id("m"),
            used_context=bool(context.get("enabled")),
            context_refs=context_refs or None,
            model=model_name,
            created_at=utcnow(),
        )
        db.add(assistant)
        db.commit()

        yield {
            "type": "meta",
            "conversationId": conversation.id,
            "userMessage": serialize_message(user_message),
            "assistantMessageId": assistant.id,
            "model": model_name,
            "usedContext": bool(context.get("enabled")),
            "contextRefs": context_refs,
            "contextReason": (
                CONTEXT_REASON_NOT_ENABLED
                if not bool(getattr(payload, "use_context", False))
                else context.get("reason", "NOT_ENABLED")
            ),
            "replayed": False,
        }
        yield {"type": "start", "assistantMessageId": assistant.id}

        started = time.monotonic()
        parts: list[str] = []
        final_status = None
        try:
            for event in stream_once(upstream, provider=provider):
                piece = event.get("content") if isinstance(event, dict) else ""
                if not isinstance(piece, str) or not piece:
                    continue
                parts.append(piece)
                yield {"type": "delta", "content": piece}

            reply = "".join(parts).strip()
            duration_ms = int((time.monotonic() - started) * 1000)
            if not reply or utf16_length(reply) > MAX_REPLY_CHARS:
                code = EMPTY_REPLY if not reply else "INVALID_RESPONSE"
                assistant.status = MSG_FAILED
                assistant.error_class = code
                assistant.duration_ms = duration_ms
                db.commit()
                status, message = error_http(code)
                final_status = MSG_FAILED
                yield {"type": "error", "errorClass": code, "status": status, "message": message}
                return

            assistant.content = reply
            assistant.status = MSG_COMPLETED
            assistant.duration_ms = duration_ms
            assistant.created_at = utcnow()
            conversation.last_message_at = assistant.created_at
            conversation.updated_at = assistant.created_at
            db.commit()
            final_status = MSG_COMPLETED
            yield {
                "type": "done",
                "assistantMessage": serialize_message(assistant),
                "model": model_name,
                "durationMs": duration_ms,
            }
        except GeneratorExit:
            # 客户端断连：保留已生成片段，但不标记 COMPLETED
            assistant.content = "".join(parts)
            assistant.status = MSG_INTERRUPTED
            assistant.duration_ms = int((time.monotonic() - started) * 1000)
            db.commit()
            final_status = MSG_INTERRUPTED
            raise
        except Exception as exc:  # noqa: BLE001 - 统一转成结构化错误事件
            normalized = normalize_error(exc)
            status, message = error_http(normalized.code)
            assistant.content = "".join(parts)
            assistant.status = MSG_FAILED
            assistant.error_class = normalized.code
            assistant.duration_ms = int((time.monotonic() - started) * 1000)
            db.commit()
            final_status = MSG_FAILED
            yield {
                "type": "error",
                "errorClass": normalized.code,
                "status": status,
                "message": message,
            }
        finally:
            if final_status is None and assistant.status == "PENDING":
                # 兜底：任何未走到终态的情况都不留 PENDING、不误标 COMPLETED
                assistant.content = "".join(parts)
                assistant.status = MSG_INTERRUPTED
                assistant.duration_ms = int((time.monotonic() - started) * 1000)
                db.commit()
