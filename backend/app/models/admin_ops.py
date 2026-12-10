"""管理端补充实体：陪诊师资质/培训/违规、人工更换陪诊师申请（手册 §9.1、§9.6、§16）。"""

from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Index, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.security import utcnow

CREDENTIAL_PENDING = "PENDING"
CREDENTIAL_APPROVED = "APPROVED"
CREDENTIAL_REJECTED = "REJECTED"

REPLACEMENT_PENDING = "PENDING_USER_CONFIRM"
REPLACEMENT_CONFIRMED = "CONFIRMED"
REPLACEMENT_REJECTED = "REJECTED"
REPLACEMENT_CANCELLED = "CANCELLED"


class ProviderCredential(Base):
    __tablename__ = "provider_credentials"
    __table_args__ = (Index("ix_credential_provider", "provider_id", "status"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    provider_id: Mapped[str] = mapped_column(String(48), ForeignKey("guides.id"), index=True)
    credential_type: Mapped[str] = mapped_column(String(32))
    credential_no: Mapped[str] = mapped_column(String(64), default="")
    object_key: Mapped[str] = mapped_column(String(255), default="")
    issued_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    expires_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default=CREDENTIAL_PENDING, index=True)
    reviewer_id: Mapped[str] = mapped_column(String(48), default="")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    note: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ProviderTrainingRecord(Base):
    __tablename__ = "provider_training_records"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    provider_id: Mapped[str] = mapped_column(String(48), ForeignKey("guides.id"), index=True)
    course: Mapped[str] = mapped_column(String(120))
    exam_result: Mapped[str] = mapped_column(String(32), default="")
    completed_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ProviderViolation(Base):
    __tablename__ = "provider_violations"
    __table_args__ = (Index("ix_violation_provider", "provider_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    provider_id: Mapped[str] = mapped_column(String(48), ForeignKey("guides.id"), index=True)
    order_id: Mapped[str] = mapped_column(String(48), default="")
    violation_type: Mapped[str] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(String(500), default="")
    penalty: Mapped[str] = mapped_column(String(200), default="")
    recorded_by: Mapped[str] = mapped_column(String(48), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ProviderReplacementRequest(Base):
    """客服协调更换陪诊师：保留原订单号，必须患者确认后才生效。"""

    __tablename__ = "provider_replacement_requests"
    __table_args__ = (Index("ix_replacement_order", "order_id", "status"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(48), ForeignKey("orders.id"), index=True)
    from_provider_id: Mapped[str] = mapped_column(String(48), default="")
    to_provider_id: Mapped[str] = mapped_column(String(48))
    reason: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(24), default=REPLACEMENT_PENDING, index=True)
    proposed_by: Mapped[str] = mapped_column(String(48), default="")
    confirmed_by: Mapped[str] = mapped_column(String(48), default="")
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    detail_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
