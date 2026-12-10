"""履约与售后：取药凭证、投诉（手册 §9、§10.5、§19.2）。"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.security import utcnow

COMPLAINT_PENDING = "PENDING"
COMPLAINT_REVIEWING = "REVIEWING"
COMPLAINT_RESOLVED = "RESOLVED"
COMPLAINT_REJECTED = "REJECTED"


class OrderPickupLog(Base):
    """陪诊师代取药记录：只证明"已提交取药记录"，不代表患者已收到或已服药。"""

    __tablename__ = "order_pickup_logs"
    __table_args__ = (Index("ix_pickup_order", "order_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(48), ForeignKey("orders.id"), index=True)
    provider_id: Mapped[str] = mapped_column(String(48), index=True)
    pickup_at: Mapped[datetime] = mapped_column(DateTime)
    receipt_object_key: Mapped[str] = mapped_column(String(255), default="")
    receipt_content_type: Mapped[str] = mapped_column(String(32), default="")
    receipt_size: Mapped[int] = mapped_column(Integer, default=0)
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class OrderComplaint(Base):
    __tablename__ = "order_complaints"
    __table_args__ = (Index("ix_complaint_order", "order_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(48), ForeignKey("orders.id"), index=True)
    applicant_id: Mapped[str] = mapped_column(String(48), ForeignKey("users.id"), index=True)
    complaint_type: Mapped[str] = mapped_column(String(32), default="other")
    description: Mapped[str] = mapped_column(String(1000), default="")
    evidence_refs: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default=COMPLAINT_PENDING, index=True)
    result: Mapped[str] = mapped_column(String(500), default="")
    handler_id: Mapped[str] = mapped_column(String(48), default="")
    handled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
