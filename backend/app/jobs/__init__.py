"""定时任务：进程内循环，每个任务都是可重跑的幂等 SQL（手册 §21.1）。

部署方式：与 API 进程分开起一个容器/进程

    python -m app.jobs.runner

不引入队列与调度框架：首期单机、任务量小，`tick()` 可被单测直接调用。
"""

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import utcnow
from app.services import late, matching, medication, payments
from app.services.orders import auto_confirm_completions


def generate_medication_tasks(db: Session, now: datetime | None = None) -> int:
    """按本地日期生成当天的服药任务。"""
    moment = now or utcnow()
    return medication.generate_tasks(db, (moment + timedelta(hours=8)).date())


TASKS = (
    ("expire_invitations", matching.expire_invitations),
    ("expire_family_payments", payments.expire_family_requests),
    ("close_unpaid_orders", payments.close_expired_orders),
    ("late_notices", late.late_notices),
    ("rematch_timeouts", late.rematch_timeouts),
    ("auto_confirm_completions", auto_confirm_completions),
    ("generate_medication_tasks", generate_medication_tasks),
    ("medication_reminders", medication.medication_reminders),
    ("generate_daily_reports", medication.generate_daily_reports),
)


def tick(db: Session, now: datetime | None = None) -> dict[str, int]:
    moment = now or utcnow()
    result: dict[str, int] = {}
    for name, task in TASKS:
        try:
            result[name] = int(task(db, moment) or 0)
        except Exception:  # 单个任务失败不影响其他任务
            db.rollback()
            result[name] = -1
    return result


def run_once() -> dict[str, int]:
    with SessionLocal() as db:
        return tick(db)
