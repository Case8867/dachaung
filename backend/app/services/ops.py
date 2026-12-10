"""运维服务：任务心跳、异常巡检、定时备份（M7.2.2）。"""

from __future__ import annotations

import logging
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.backup import BackupError, backup_database
from app.core.config import BASE_DIR, get_settings
from app.core.metrics import set_gauge
from app.core.security import new_id, utcnow
from app.models import (
    BackupRun,
    JobHeartbeat,
    Order,
    PaymentOrder,
    ProviderSettlement,
    Refund,
)
from app.models import payment as pay

logger = logging.getLogger("ops")


def beat_start(db: Session, name: str) -> None:
    row = db.get(JobHeartbeat, name)
    if row is None:
        row = JobHeartbeat(name=name, last_started_at=utcnow())
        db.add(row)
    else:
        row.last_started_at = utcnow()
    db.commit()


def beat_finish(
    db: Session, name: str, ok: bool, error: str = "", result: str = ""
) -> None:
    row = db.get(JobHeartbeat, name)
    if row is None:
        row = JobHeartbeat(name=name, last_started_at=utcnow())
        db.add(row)
    row.last_finished_at = utcnow()
    row.last_result = result or ("OK" if ok else "FAILED")
    if ok:
        row.consecutive_failures = 0
        row.last_error = ""
    else:
        row.consecutive_failures += 1
        row.last_error = error[:500]
    db.commit()


def heartbeat_snapshot(db: Session) -> list[dict]:
    rows = db.scalars(select(JobHeartbeat)).all()
    return [
        {
            "name": row.name,
            "lastFinishedAt": row.last_finished_at.isoformat() + "Z"
            if row.last_finished_at
            else None,
            "lastResult": row.last_result,
            "consecutiveFailures": row.consecutive_failures,
            "lastError": row.last_error,
        }
        for row in rows
    ]


def anomaly_counts(db: Session, now: datetime | None = None) -> dict[str, int]:
    """只读统计，供巡检任务与 /metrics 共用。"""
    moment = now or utcnow()
    stale = moment - timedelta(hours=24)
    return {
        "refunds_pending_over_24h": int(
            db.scalar(
                select(func.count(Refund.id)).where(
                    Refund.status == pay.PAYMENT_REFUND_PENDING,
                    Refund.created_at < stale,
                )
            )
            or 0
        ),
        "orders_completed_without_settlement": int(
            db.scalar(
                select(func.count(Order.id)).where(
                    Order.status == "COMPLETED",
                    Order.completed_at.is_not(None),
                    Order.completed_at < moment - timedelta(minutes=10),
                    ~select(ProviderSettlement.id)
                    .where(ProviderSettlement.order_id == Order.id)
                    .exists(),
                )
            )
            or 0
        ),
        "payments_stuck_paying": int(
            db.scalar(
                select(func.count(PaymentOrder.id)).where(
                    PaymentOrder.status == pay.PAYMENT_PAYING,
                    PaymentOrder.created_at < moment - timedelta(minutes=15),
                )
            )
            or 0
        ),
        "disputes_paused_over_72h": int(
            db.scalar(
                select(func.count(Order.id)).where(
                    Order.settlement_status.like("PAUSED%"),
                    Order.updated_at < moment - timedelta(hours=72),
                )
            )
            or 0
        ),
    }


def inspect_anomalies(db: Session, now: datetime | None = None) -> dict[str, int]:
    """可观测性巡检：退款挂起、完成未结算、支付卡住、争议超时。"""
    counts = anomaly_counts(db, now)
    for name, value in counts.items():
        set_gauge(f"business_{name}", value)
        if value:
            logger.warning("ops anomaly: %s=%s", name, value)
    return counts


def _resolve_backup_dir() -> Path:
    settings = get_settings()
    if not settings.backup_dir:
        raise BackupError("未配置 BACKUP_DIR")
    path = Path(settings.backup_dir)
    if not path.is_absolute():
        path = BASE_DIR / path
    return path


def _assert_separate_from_database(path: Path) -> None:
    settings = get_settings()
    url = settings.database_url
    if url.startswith("sqlite"):
        db_path = Path(url.split("sqlite:///", 1)[-1])
        if not db_path.is_absolute():
            db_path = (BASE_DIR / db_path).resolve()
        else:
            db_path = db_path.resolve()
        candidate = path.resolve()
        if candidate == db_path.parent:
            raise BackupError("备份目录不能与数据库文件同目录")
        if db_path in candidate.parents:
            raise BackupError("备份目录不能包含数据库文件")


def run_scheduled_backup(db: Session, now: datetime | None = None) -> int:
    """每天在 BACKUP_HOUR 之后执行一次备份；失败留下记录并抛错由任务层告警。"""
    settings = get_settings()
    moment = now or utcnow()
    local = moment + timedelta(hours=8)
    if local.hour < settings.backup_hour:
        return 0
    if not settings.backup_dir:
        # 开发环境未配置备份目录：不视为失败，生产校验会强制要求 BACKUP_DIR
        logger.warning("scheduled backup skipped: BACKUP_DIR not configured")
        return 0
    today = local.date()
    day_start = datetime(today.year, today.month, today.day) - timedelta(hours=8)
    day_end = day_start + timedelta(days=1)
    existing = db.scalar(
        select(BackupRun).where(
            BackupRun.started_at >= day_start,
            BackupRun.started_at < day_end,
            BackupRun.status == "SUCCESS",
        )
    )
    if existing is not None:
        return 0

    run = BackupRun(id=new_id("backup"), target=str(settings.backup_dir))
    db.add(run)
    db.commit()
    try:
        path = _resolve_backup_dir()
        _assert_separate_from_database(path)
        path.mkdir(parents=True, exist_ok=True)
        target = backup_database(settings.database_url, path, label="scheduled")
    except Exception as exc:  # noqa: BLE001
        run.status = "FAILED"
        run.finished_at = utcnow()
        run.error = f"{type(exc).__name__}: {exc}"[:500]
        db.commit()
        set_gauge("backup_last_success_timestamp", 0)
        logger.exception("scheduled backup failed")
        raise

    run.status = "SUCCESS"
    run.finished_at = utcnow()
    run.target = str(target)
    run.size_bytes = target.stat().st_size if target.exists() else 0
    db.commit()
    set_gauge("backup_last_success_timestamp", moment.timestamp())
    _prune_backups(path, settings.backup_keep_days)
    return 1


def _prune_backups(path: Path, keep_days: int) -> None:
    if keep_days <= 0:
        return
    cutoff = utcnow() - timedelta(days=keep_days)
    for suffix in ("*.db", "*.sql"):
        for item in path.glob(suffix):
            created = datetime.fromtimestamp(item.stat().st_mtime, timezone.utc).replace(
                tzinfo=None
            )
            if created < cutoff:
                item.unlink(missing_ok=True)


def backup_snapshot(db: Session) -> dict:
    row = db.scalar(select(BackupRun).order_by(BackupRun.started_at.desc()))
    if row is None:
        return {"lastStatus": "", "lastStartedAt": None, "lastError": "", "target": ""}
    return {
        "lastStatus": row.status,
        "lastStartedAt": row.started_at.isoformat() + "Z",
        "lastError": row.error,
        "target": row.target,
    }
