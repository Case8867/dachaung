"""AI 助手会话与消息（M7.2.8-A）。

边界：
- 会话归属账号，但内容绑定具体就诊人（`patient_id` 创建后不可变）；
- A 阶段不读取任何健康资料，`used_context` 恒为 False；
- 消息只保存文本，不保存文件字节、不保存完整提示词。
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.security import utcnow

CONV_ACTIVE = "ACTIVE"
CONV_ARCHIVED = "ARCHIVED"
CONV_DELETED = "DELETED"

CONVERSATION_STATES = (CONV_ACTIVE, CONV_ARCHIVED, CONV_DELETED)

MSG_USER = "user"
MSG_ASSISTANT = "assistant"
MSG_TOOL = "tool"

MSG_PENDING = "PENDING"
MSG_COMPLETED = "COMPLETED"
MSG_FAILED = "FAILED"
MSG_INTERRUPTED = "INTERRUPTED"

MESSAGE_STATES = (MSG_PENDING, MSG_COMPLETED, MSG_FAILED, MSG_INTERRUPTED)

SAFETY_NORMAL = "NORMAL"
SAFETY_EMERGENCY = "EMERGENCY"
SAFETY_MEDICAL_BOUNDARY = "MEDICAL_BOUNDARY"
SAFETY_INJECTION = "INJECTION_SUSPECTED"

# A 阶段健康上下文一律关闭；B/D 阶段才会改为可配置
CONTEXT_REASON_NOT_ENABLED = "NOT_ENABLED"


class AiConversation(Base):
    __tablename__ = "ai_conversations"
    __table_args__ = (
        Index("ix_conv_user_status", "user_id", "status", "last_message_at"),
        Index("ix_conv_patient", "patient_id"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(48), index=True)
    # 创建后不可变更：切换就诊人必须新建会话，避免上下文串档
    patient_id: Mapped[str] = mapped_column(String(48), default="", index=True)
    title: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(16), default=CONV_ACTIVE, index=True)
    context_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    context_code: Mapped[str] = mapped_column(String(40), default="")
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class AiMessage(Base):
    __tablename__ = "ai_messages"
    __table_args__ = (
        UniqueConstraint(
            "conversation_id", "client_message_id", name="uq_ai_msg_client"
        ),
        Index("ix_ai_msg_conv", "conversation_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(String(48), index=True)
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default=MSG_COMPLETED)
    safety_label: Mapped[str] = mapped_column(String(24), default=SAFETY_NORMAL)
    # 幂等键：客户端生成；服务端生成的消息使用 "srv_<id>" 占位，避免空串唯一冲突
    client_message_id: Mapped[str] = mapped_column(String(64), default="")
    used_context: Mapped[bool] = mapped_column(Boolean, default=False)
    context_refs: Mapped[list | None] = mapped_column(JSON, nullable=True)
    error_class: Mapped[str] = mapped_column(String(32), default="")
    model: Mapped[str] = mapped_column(String(64), default="")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
