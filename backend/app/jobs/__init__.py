"""定时任务：每个任务都是可重跑的幂等 SQL（手册 §21.1）。

部署方式：与 API 进程分开起一个容器/进程

    python -m app.jobs.runner            # 常驻循环
    python -m app.jobs.runner --once     # 只跑一轮（排查/发布前检查）

`tick()` 可被单测直接调用；`tasks` 参数用于注入失败任务，验证失败会被记录。
"""

import logging
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import utcnow
from app.services import late, matching, medication, payments
from app.services.orders import auto_confirm_completions

logger = logging.getLogger("jobs")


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


def tick(
    db: Session,
    now: datetime | None = None,
    tasks: tuple | None = None,
) -> dict[str, int]:
    moment = now or utcnow()
    result: dict[str, int] = {}
    for name, task in tasks if tasks is not None else TASKS:
        try:
            result[name] = int(task(db, moment) or 0)
        except Exception:  # 单个任务失败不影响其他任务，但必须留下日志
            db.rollback()
            result[name] = -1
            logger.exception("job failed: %s", name)
    return result


def failed_tasks(result: dict[str, int]) -> list[str]:
    return [name for name, value in result.items() if value < 0]


def run_once() -> dict[str, int]:
    with SessionLocal() as db:
        return tick(db)
