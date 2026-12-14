from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.security import utcnow


class BindingInvite(Base):
    __tablename__ = "binding_invites"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    token_digest: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    owner_id: Mapped[str] = mapped_column(String(48), ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Binding(Base):
    __tablename__ = "bindings"
    __table_args__ = (
        UniqueConstraint("requester_id", "target_id", name="uq_binding_pair"),
        Index("ix_binding_pair", "requester_id", "target_id"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    requester_id: Mapped[str] = mapped_column(String(48), ForeignKey("users.id"), index=True)
    target_id: Mapped[str] = mapped_column(String(48), ForeignKey("users.id"), index=True)
    state: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        Index("ix_order_owner_created", "owner_id", "created_at"),
        Index("ix_order_guide_created", "guide_id", "created_at"),
        Index("ix_order_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(48), ForeignKey("users.id"), index=True)
    patient_id: Mapped[str] = mapped_column(String(48), index=True)
    patient_name: Mapped[str] = mapped_column(String(64), default="")
    customer_name: Mapped[str] = mapped_column(String(64), default="")
    hospital_id: Mapped[str] = mapped_column(String(48), ForeignKey("hospitals.id"), index=True)
    hospital: Mapped[str] = mapped_column(String(128), default="")
    city: Mapped[str] = mapped_column(String(60), default="")
    department: Mapped[str] = mapped_column(String(64), default="")
    doctor_id: Mapped[str] = mapped_column(String(48), default="")
    doctor_name: Mapped[str] = mapped_column(String(64), default="")
    guide_id: Mapped[str] = mapped_column(String(48), default="", index=True)
    guide_name: Mapped[str] = mapped_column(String(64), default="")
    meeting: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    visit_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    # 约定见面/开始时间（迟到判定基准，手册 §4.3、§9.5）
    expected_meet_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    departure_address: Mapped[str] = mapped_column(String(255), default="")
    patient_needs: Mapped[str] = mapped_column(String(120), default="")
    # 套餐与金额快照（金额：整数分）
    package_id: Mapped[str] = mapped_column(String(48), default="", index=True)
    package_version_id: Mapped[str] = mapped_column(String(48), default="")
    amount_cents: Mapped[int] = mapped_column(Integer, default=0)
    upgrade_amount_cents: Mapped[int] = mapped_column(Integer, default=0)
    # 分状态存储，避免一个字段承担所有含义（手册 §7.1）
    payment_status: Mapped[str] = mapped_column(String(24), default="UNPAID", index=True)
    registration_status: Mapped[str] = mapped_column(String(16), default="NOT_STARTED")
    settlement_status: Mapped[str] = mapped_column(String(24), default="")
    provider_pick_mode: Mapped[str] = mapped_column(String(16), default="platform")
    summary_share_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    provider_upload_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    medication_pickup_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    accept_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    pay_deadline_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    service_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # 履约与售后（M3）
    late_stage: Mapped[int] = mapped_column(Integer, default=0)  # 0/1/2/3 = 未迟到/10/15/30 分钟
    rematch_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cs_handoff_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cancel_stage: Mapped[str] = mapped_column(String(24), default="")
    refund_cents: Mapped[int] = mapped_column(Integer, default=0)
    # 进入售后前的主状态，用于投诉/售后处理完成后精确恢复（M7.2.5）
    pre_aftersale_status: Mapped[str] = mapped_column(
        String(16), default="", server_default=""
    )
    # 进入售后的来源：complaint / rematch_timeout / cancel_request / cancel_refund_pending
    aftersale_source: Mapped[str] = mapped_column(
        String(24), default="", server_default=""
    )
    # 下单时的医院坐标快照：只有正式核验 GCJ02 才有值，之后改目录不影响历史订单
    hospital_latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    hospital_longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    hospital_coordinate_system: Mapped[str] = mapped_column(String(16), default="")
    hospital_branch_id: Mapped[str] = mapped_column(String(48), default="")
    hospital_branch_name: Mapped[str] = mapped_column(String(64), default="")
    # 历史列：M2 起金额以 amount_cents 为准，这里仅保留旧数据的元值
    budget_min: Mapped[int] = mapped_column(Integer, default=0)
    budget_max: Mapped[int] = mapped_column(Integer, default=0)
    service_items: Mapped[list] = mapped_column(JSON, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="WAIT_PROVIDER")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class OrderEvent(Base):
    __tablename__ = "order_events"
    __table_args__ = (Index("ix_event_order_time", "order_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(48), ForeignKey("orders.id"), index=True)
    title: Mapped[str] = mapped_column(String(64))
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    by_name: Mapped[str] = mapped_column(String(64), default="")
    # 结构化履约信息（手册 §9.3、§22.5）：时间轴与履约记录共用一张表
    event_type: Mapped[str] = mapped_column(String(32), default="")
    actor_id: Mapped[str] = mapped_column(String(48), default="")
    source: Mapped[str] = mapped_column(String(16), default="system")
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    abnormal_reason: Mapped[str] = mapped_column(String(200), default="")
    payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        UniqueConstraint("order_id", "sender_id", "client_id", name="uq_chat_client"),
        Index("ix_chat_order_time", "order_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(48), ForeignKey("orders.id"), index=True)
    sender_id: Mapped[str] = mapped_column(String(48), index=True)
    sender_name: Mapped[str] = mapped_column(String(64), default="")
    client_id: Mapped[str] = mapped_column(String(100))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Review(Base):
    __tablename__ = "reviews"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    order_id: Mapped[str] = mapped_column(
        String(48), ForeignKey("orders.id"), unique=True, index=True
    )
    rating: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class MedicalRecord(Base):
    __tablename__ = "medical_records"
    __table_args__ = (
        Index("ix_record_owner_created", "owner_id", "created_at"),
        Index("ix_record_patient_status", "patient_id", "verification_status"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(48), ForeignKey("users.id"), index=True)
    # 资料归属的就诊人档案（M1 引入；历史数据由迁移回填本人档案）
    patient_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(120))
    hospital: Mapped[str] = mapped_column(String(128), default="")
    patient_name: Mapped[str] = mapped_column(String(64), default="")
    record_date: Mapped[date] = mapped_column(Date)
    # 就诊日期是否由用户明确提供（手册 §11.3：不得用上传时间冒充）
    visit_date_provided: Mapped[bool] = mapped_column(Boolean, default=False)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    content_type: Mapped[str] = mapped_column(String(32))
    file_size: Mapped[int] = mapped_column(Integer)
    # 批次上传与确认归档（M4）
    upload_batch_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    hospital_branch_id: Mapped[str] = mapped_column(String(48), default="")
    department: Mapped[str] = mapped_column(String(64), default="")
    record_type: Mapped[str] = mapped_column(String(32), default="other")
    source_type: Mapped[str] = mapped_column(String(32), default="USER_UPLOAD")
    verification_status: Mapped[str] = mapped_column(
        String(32), default="USER_CONFIRMED", index=True
    )
    uploader_id: Mapped[str] = mapped_column(String(48), default="")
    confirmed_by: Mapped[str] = mapped_column(String(48), default="")
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Reminder(Base):
    __tablename__ = "reminders"
    __table_args__ = (Index("ix_reminder_owner_created", "owner_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(48), ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(40))
    content: Mapped[str] = mapped_column(String(300))
    remind_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RecordGrant(Base):
    __tablename__ = "record_grants"
    __table_args__ = (Index("ix_grant_record", "record_id", "recipient_id"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    record_id: Mapped[str] = mapped_column(String(48), ForeignKey("medical_records.id"), index=True)
    owner_id: Mapped[str] = mapped_column(String(48), ForeignKey("users.id"), index=True)
    recipient_id: Mapped[str] = mapped_column(String(48), ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (Index("ix_message_recipient", "recipient_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    recipient_id: Mapped[str] = mapped_column(String(48), ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(128))
    content: Mapped[str] = mapped_column(Text, default="")
    target: Mapped[str] = mapped_column(String(255), default="")
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
