"""运维端点与后台任务：健康检查、指标、心跳、巡检、备份。"""

import sqlite3
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.backup import BackupError
from app.core.database import SessionLocal
from app.core.security import utcnow
from app.jobs import tick
from app.models import BackupRun, JobHeartbeat, ProviderSettlement, Refund
from app.services import ops
from tests.support import BASE, completed_order, make_actors

WORK = Path(__file__).resolve().parents[2] / ".pytest-records" / "ops-tests"


def test_ready_endpoint(client: TestClient):
    response = client.get(f"{BASE}/health/ready")
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["status"] == "ready"
    assert data["database"] == "ok"


def test_metrics_endpoint_exposes_counters_and_gauges(client: TestClient):
    client.get(f"{BASE}/health")
    response = client.get(f"{BASE}/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    text = response.text
    assert "http_requests_total" in text
    assert "db_up 1" in text
    assert "business_refunds_pending_over_24h" in text


def test_tick_writes_heartbeat(client: TestClient):
    with SessionLocal() as db:
        tick(db, utcnow(), tasks=(("noop", lambda db, now: 0),))
        row = db.scalar(select(JobHeartbeat).where(JobHeartbeat.name == "jobs"))
        assert row is not None
        assert row.last_finished_at is not None
        assert row.last_result == "OK"
        assert row.consecutive_failures == 0


def test_failed_tick_records_failure(client: TestClient):
    def boom(db, now):
        raise RuntimeError("boom")

    with SessionLocal() as db:
        tick(db, utcnow(), tasks=(("boom", boom),))
        db.expire_all()
        row = db.scalar(select(JobHeartbeat).where(JobHeartbeat.name == "jobs"))
        assert row.last_result == "FAILED"
        assert row.consecutive_failures == 1
        assert "boom" in row.last_error


def test_anomalies_are_detected(client: TestClient):
    actors = make_actors(
        [
            ("owner", "usr_ops_owner", "user"),
            ("guide", "usr_ops_guide", "guide", "guide_001"),
        ]
    )
    order = completed_order(client, actors)

    with SessionLocal() as db:
        # 完成订单但删掉结算账本 → 缺少结算
        settlement = db.scalar(
            select(ProviderSettlement).where(ProviderSettlement.order_id == order["id"])
        )
        db.delete(settlement)
        row = db.get(__import__("app.models", fromlist=["Order"]).Order, order["id"])
        row.completed_at = utcnow() - timedelta(hours=1)
        # 挂起超过 24 小时的退款
        db.add(
            Refund(
                id="refund_stale_ops",
                order_id=order["id"],
                payment_id="missing_payment_for_ops",
                amount_cents=100,
                reason="巡检测试",
                status="REFUND_PENDING",
                created_at=utcnow() - timedelta(hours=30),
            )
        )
        db.commit()
        counts = ops.anomaly_counts(db)

    assert counts["refunds_pending_over_24h"] >= 1
    assert counts["orders_completed_without_settlement"] >= 1


def make_sqlite(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE demo (id TEXT PRIMARY KEY)")
        conn.execute("INSERT INTO demo VALUES ('a')")
        conn.commit()


def patch_settings(monkeypatch, db_path: Path, backup_dir: Path):
    fake = SimpleNamespace(
        database_url=f"sqlite:///{db_path}",
        backup_dir=str(backup_dir),
        backup_hour=3,
        backup_keep_days=7,
    )
    monkeypatch.setattr(ops, "get_settings", lambda: fake)
    return fake


def test_backup_runs_once_per_day(client: TestClient, monkeypatch):
    db_path = WORK / "source.db"
    make_sqlite(db_path)
    backup_dir = WORK / "backups"
    patch_settings(monkeypatch, db_path, backup_dir)

    with SessionLocal() as db:
        moment = utcnow()
        assert ops.run_scheduled_backup(db, moment) == 1
        rows = db.scalars(select(BackupRun)).all()
        assert rows and rows[-1].status == "SUCCESS"
        assert Path(rows[-1].target).exists()
        assert ops.run_scheduled_backup(db, moment) == 0


def test_backup_failure_is_recorded(client: TestClient, monkeypatch):
    db_path = WORK / "source2.db"
    make_sqlite(db_path)
    patch_settings(monkeypatch, db_path, db_path.parent)

    with SessionLocal() as db:
        moment = utcnow().replace(hour=20, minute=0, second=0, microsecond=0)
        with pytest.raises(BackupError):
            ops.run_scheduled_backup(db, moment)
        db.expire_all()
        rows = db.scalars(select(BackupRun)).all()
        assert rows and rows[-1].status == "FAILED"
        assert "同目录" in rows[-1].error


def test_backup_skipped_before_configured_hour(client: TestClient, monkeypatch):
    fake = SimpleNamespace(
        database_url="sqlite:///whatever.db",
        backup_dir="",
        backup_hour=3,
        backup_keep_days=7,
    )
    monkeypatch.setattr(ops, "get_settings", lambda: fake)
    with SessionLocal() as db:
        moment = utcnow().replace(hour=18, minute=0, second=0, microsecond=0)  # 本地 02:00
        assert ops.run_scheduled_backup(db, moment) == 0
