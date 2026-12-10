"""运维端点：Prometheus 指标与就绪检查（M7.2.2）。"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import engine, get_db
from app.core.metrics import render, set_gauge
from app.core.migrations import pending_ids
from app.core.responses import ok
from app.core.security import utcnow
from app.services import ops

router = APIRouter(tags=["ops"])


@router.get("/health/ready")
def ready(db: Session = Depends(get_db)) -> dict:
    """就绪检查：数据库可用 + 无待执行迁移。失败时由异常处理器返回 503。"""
    from app.core.responses import ApiError

    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        raise ApiError(503, "数据库不可用") from exc
    pending = pending_ids(engine)
    if pending:
        raise ApiError(503, "存在未执行的数据库迁移：" + ", ".join(pending))
    return ok({"status": "ready", "database": "ok", "pendingMigrations": []})


@router.get("/metrics", response_class=PlainTextResponse)
def metrics(db: Session = Depends(get_db)) -> PlainTextResponse:
    try:
        db.execute(text("SELECT 1"))
        set_gauge("db_up", 1)
        counts = ops.anomaly_counts(db)
        for name, value in counts.items():
            set_gauge(f"business_{name}", value)

        from app.models import JobHeartbeat, BackupRun

        heartbeats = db.query(JobHeartbeat).all()
        if heartbeats:
            now = utcnow().replace(tzinfo=timezone.utc).timestamp()
            finished = [
                row.last_finished_at.replace(tzinfo=timezone.utc).timestamp()
                for row in heartbeats
                if row.last_finished_at
            ]
            set_gauge(
                "jobs_last_success_age_seconds",
                max(0.0, now - max(finished)) if finished else -1,
            )
            set_gauge(
                "jobs_consecutive_failures_total",
                sum(row.consecutive_failures for row in heartbeats),
            )
        last_backup = db.query(BackupRun).filter(BackupRun.status == "SUCCESS").order_by(
            BackupRun.started_at.desc()
        ).first()
        set_gauge(
            "backup_last_success_timestamp",
            last_backup.started_at.replace(tzinfo=timezone.utc).timestamp()
            if last_backup
            else 0,
        )
    except Exception:  # noqa: BLE001 - 指标端点不能因数据库异常而 500
        set_gauge("db_up", 0)
    return PlainTextResponse(render(), media_type="text/plain; version=0.0.4")
