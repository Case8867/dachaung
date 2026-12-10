"""用药与家庭协同：计划、条目、服药任务、日报、风险事件（手册 §13–15、§19.2）。"""

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.security import utcnow

PLAN_DRAFT = "DRAFT"
PLAN_ACTIVE = "ACTIVE"
PLAN_PAUSED = "PAUSED"
PLAN_ENDED = "ENDED"

TASK_PENDING = "PENDING_CONFIRM"
TASK_TAKEN = "CONFIRMED_TAKEN"
TASK_NO_RECORD = "NO_RECORD"

RISK_NORMAL = "NORMAL"
RISK_HIGH = "HIGH"
RISK_EMERGENCY = "EMERGENCY"

RISK_OPEN = "OPEN"
RISK_ACKED = "ACKED"
RISK_CLOSED = "CLOSED"


class MedicationPlan(Base):
    __tablename__ = "medication_plans"
    __table_args__ = (Index("ix_plan_patient", "patient_id", "status"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(48), index=True)
    source_record_id: Mapped[str] = mapped_column(String(48), default="")
    source_type: Mapped[str] = mapped_column(String(32), default="USER_INPUT")
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(16), default=PLAN_ACTIVE, index=True)
    confirmed_by: Mapped[str] = mapped_column(String(48), default="")
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by: Mapped[str] = mapped_column(String(48), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class MedicationItem(Base):
    __tablename__ = "medication_items"
    __table_args__ = (Index("ix_item_plan", "plan_id"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    plan_id: Mapped[str] = mapped_column(String(48), ForeignKey("medication_plans.id"), index=True)
    drug_name: Mapped[str] = mapped_column(String(120))
    dose: Mapped[str] = mapped_column(String(64), default="")
    unit: Mapped[str] = mapped_column(String(32), default="")
    # 例如 ["08:00", "20:00"]；提醒时间完全来自已确认计划
    times: Mapped[list] = mapped_column(JSON, default=list)
    timing: Mapped[str] = mapped_column(String(32), default="")  # 餐前/餐后/随餐
    instructions: Mapped[str] = mapped_column(String(200), default="")
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class MedicationTask(Base):
    __tablename__ = "medication_tasks"
    __table_args__ = (
        UniqueConstraint("item_id", "scheduled_at", name="uq_task_item_time"),
        Index("ix_task_patient_time", "patient_id", "scheduled_at"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    plan_id: Mapped[str] = mapped_column(String(48), ForeignKey("medication_plans.id"), index=True)
    item_id: Mapped[str] = mapped_column(String(48), ForeignKey("medication_items.id"), index=True)
    patient_id: Mapped[str] = mapped_column(String(48), index=True)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    status: Mapped[str] = mapped_column(String(24), default=TASK_PENDING, index=True)
    # 0=仅生成 1=已二次提醒 2=已通知家属
    reminder_stage: Mapped[int] = mapped_column(Integer, default=0)
    confirmed_by: Mapped[str] = mapped_column(String(48), default="")
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class DailyReport(Base):
    __tablename__ = "daily_reports"
    __table_args__ = (UniqueConstraint("patient_id", "report_date", name="uq_daily_report"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(48), index=True)
    report_date: Mapped[date] = mapped_column(Date, index=True)
    content_json: Mapped[dict] = mapped_column(JSON, default=dict)
    has_important_event: Mapped[bool] = mapped_column(Boolean, default=False)
    notified: Mapped[bool] = mapped_column(Boolean, default=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RiskRule(Base):
    __tablename__ = "risk_rules"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    level: Mapped[str] = mapped_column(String(16), default=RISK_NORMAL)
    definition_json: Mapped[dict] = mapped_column(JSON, default=dict)
    reviewer_id: Mapped[str] = mapped_column(String(48), default="")
    status: Mapped[str] = mapped_column(String(16), default="DRAFT", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RiskEvent(Base):
    __tablename__ = "risk_events"
    __table_args__ = (Index("ix_risk_patient", "patient_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(48), index=True)
    rule_id: Mapped[str] = mapped_column(String(48), default="")
    level: Mapped[str] = mapped_column(String(16), default=RISK_NORMAL)
    source_refs: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default=RISK_OPEN, index=True)
    message: Mapped[str] = mapped_column(String(300), default="")
    acknowledged_by: Mapped[str] = mapped_column(String(48), default="")
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
