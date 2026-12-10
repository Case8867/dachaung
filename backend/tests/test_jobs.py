"""定时任务：直接在给定时间点调用 tick，不依赖真实等待。"""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core import states
from app.core.database import SessionLocal
from app.core.security import utcnow
from app.jobs import failed_tasks, tick
from app.models import Order, ProviderSettlement
from tests.support import accept, arrived, create_order, finish, make_actors, pay


@pytest.fixture
def actors() -> dict:
    return make_actors(
        [
            ("owner", "usr_job_owner", "user"),
            ("guide", "usr_job_guide", "guide", "guide_001"),
        ]
    )


def test_tick_closes_unpaid_orders(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])

    with SessionLocal() as db:
        result = tick(db, utcnow() + timedelta(hours=3))
        assert result["close_unpaid_orders"] == 1
        assert db.get(Order, order["id"]).status == states.ORDER_CANCELLED


def test_tick_auto_confirms_completion_after_24h(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])
    pay(client, actors["owner"], order["id"])
    arrived(client, actors["guide"], order["id"])
    finish(client, actors["guide"], order["id"])

    with SessionLocal() as db:
        early = tick(db, utcnow() + timedelta(hours=2))
        assert early["auto_confirm_completions"] == 0
        assert db.get(Order, order["id"]).status == states.ORDER_PENDING_CONFIRM

        later = tick(db, utcnow() + timedelta(hours=25))
        assert later["auto_confirm_completions"] == 1
        row = db.get(Order, order["id"])
        assert row.status == states.ORDER_COMPLETED
        assert row.settlement_status == "SETTLEMENT_INITIATED"
        settlement = db.query(ProviderSettlement).filter_by(order_id=order["id"]).one()
        assert settlement.gross_cents == 19900
        assert settlement.commission_cents == 2388  # 12% 抽成
        assert settlement.net_cents == 17512


def test_tick_is_idempotent(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])

    with SessionLocal() as db:
        assert tick(db, utcnow() + timedelta(hours=3))["close_unpaid_orders"] == 1
        assert tick(db, utcnow() + timedelta(hours=4))["close_unpaid_orders"] == 0


def test_tick_reports_no_work(client: TestClient):
    with SessionLocal() as db:
        result = tick(db)
        assert set(result) == {
            "expire_invitations",
            "expire_family_payments",
            "close_unpaid_orders",
            "late_notices",
            "rematch_timeouts",
            "auto_confirm_completions",
            "generate_medication_tasks",
            "medication_reminders",
            "generate_daily_reports",
            "inspect_anomalies",
            "scheduled_backup",
        }
        assert all(value == 0 for value in result.values())


def test_failed_task_is_visible_in_result(client: TestClient, caplog):
    def boom(db, now):
        raise RuntimeError("boom")

    def ok(db, now):
        return 3

    with SessionLocal() as db:
        result = tick(db, tasks=(("boom", boom), ("ok", ok)))

    assert result == {"boom": -1, "ok": 3}
    assert failed_tasks(result) == ["boom"]
    # 失败必须打日志，不能静默
    assert any("boom" in record.message for record in caplog.records)
