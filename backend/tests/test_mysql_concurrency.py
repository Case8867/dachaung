"""MySQL 并发与交易一致性测试（需要真实 MySQL，设置 MYSQL_TEST_URL）。

这些用例直接调用服务层，用多个独立 Session/线程模拟并发请求；
SQLite 下不具备同等行锁语义，所以只在 MySQL 上跑。

    MYSQL_TEST_URL=mysql+pymysql://root:pass@127.0.0.1:3307/ancheng_concurrency?charset=utf8mb4 \
      pytest tests/test_mysql_concurrency.py -q
"""

from __future__ import annotations

import os
import threading
from datetime import timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app.core import states
from app.core.database import make_engine
from app.core.locks import job_lock
from app.core.migrations import apply_pending
from app.core.security import new_id, utcnow
from app.models import (
    Guide,
    Hospital,
    Order,
    OrderComplaint,
    OrderEvent,
    PatientProfile,
    PaymentCallback,
    PaymentOrder,
    ProviderAssignment,
    ProviderSettlement,
    Refund,
    User,
)
from app.models import payment as pay
from app.services import orders as order_service
from app.services import payments, pricing, settlement

MYSQL_URL = os.environ.get("MYSQL_TEST_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not MYSQL_URL, reason="未配置 MYSQL_TEST_URL；并发一致性只在真实 MySQL 上验证"
)

AMOUNT = 19900


@pytest.fixture(scope="module")
def engine():
    from app.models import Base

    eng = make_engine(MYSQL_URL)
    with eng.begin() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(text(f"DROP TABLE IF EXISTS {table.name}"))
        conn.execute(text("SET FOREIGN_KEY_CHECKS=1"))
    apply_pending(eng)
    Base.metadata.create_all(bind=eng)
    yield eng
    eng.dispose()


@pytest.fixture(scope="module")
def session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture(scope="module", autouse=True)
def seeded(engine, session_factory):
    """整个模块只造一次基础数据，避免重复主键。"""
    seed(session_factory)


def seed(factory) -> dict:
    with factory() as db:
        for user_id, role, guide_id in (
            ("u_owner", "user", ""),
            ("u_guide1", "guide", "g1"),
            ("u_guide2", "guide", "g2"),
        ):
            db.add(User(id=user_id, name=user_id, role=role, guide_id=guide_id))
        db.flush()
        db.add(
            Hospital(
                id="h1",
                name="测试医院",
                city="北京市",
                address="测试地址",
                status="active",
                source="test",
            )
        )
        db.add(
            PatientProfile(
                id="p1",
                owner_user_id="u_owner",
                self_user_id="u_owner",
                display_name="就诊人",
                relation_to_owner="self",
                gender="",
                status="active",
            )
        )
        for guide_id, user_id in (("g1", "u_guide1"), ("g2", "u_guide2")):
            db.add(
                Guide(
                    id=guide_id,
                    user_id=user_id,
                    name=guide_id,
                    city="北京市",
                    hospital_ids=["h1"],
                    review_status="approved",
                    service_status="available",
                )
            )
        pricing.ensure_packages(db)
        pricing.set_price(db, "normal", AMOUNT)
        pricing.set_commission(db, 1200)
        db.commit()
    return {"owner": "u_owner", "guide1": "u_guide1", "guide2": "u_guide2"}


def make_order(factory, status=states.ORDER_WAIT_PAYMENT, **overrides) -> str:
    with factory() as db:
        order = Order(
            id=new_id("o"),
            owner_id="u_owner",
            patient_id="p1",
            patient_name="就诊人",
            hospital_id="h1",
            hospital="测试医院",
            city="北京市",
            department="内科",
            visit_at=utcnow() + timedelta(days=1),
            amount_cents=AMOUNT,
            status=status,
            pay_deadline_at=utcnow() + timedelta(hours=2),
            guide_id=overrides.get("guide_id", ""),
            guide_name=overrides.get("guide_name", ""),
        )
        for key, value in overrides.items():
            setattr(order, key, value)
        db.add(order)
        db.commit()
        return order.id


def make_payment(factory, order_id: str, status=pay.PAYMENT_PAYING) -> str:
    with factory() as db:
        payment = PaymentOrder(
            id="pay_" + utcnow().strftime("%H%M%S%f"),
            order_id=order_id,
            payer_user_id="u_owner",
            amount_cents=AMOUNT,
            channel="mock",
            merchant_trade_no="trade_" + utcnow().strftime("%H%M%S%f"),
            idempotency_key="idem_" + utcnow().strftime("%H%M%S%f"),
            status=status,
            paid_at=utcnow() if status == pay.PAYMENT_PAID else None,
        )
        db.add(payment)
        db.commit()
        return payment.id


def callback_payload(payment_id: str, trade_no: str) -> dict:
    return {
        "merchantTradeNo": f"trade-{payment_id}",
        "tradeNo": trade_no,
        "amountCents": AMOUNT,
        "status": "SUCCESS",
    }


def run_parallel(functions):
    results = []
    barrier = threading.Barrier(len(functions))

    def wrapped(fn):
        barrier.wait()
        try:
            results.append(("ok", fn()))
        except Exception as exc:  # noqa: BLE001
            results.append(("err", type(exc).__name__))

    threads = [threading.Thread(target=wrapped, args=(fn,)) for fn in functions]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


def test_concurrent_callbacks_create_single_payment_record(engine, session_factory):
    order_id = make_order(session_factory, status=states.ORDER_WAIT_PAYMENT)
    payment_id = make_payment(session_factory, order_id)
    with session_factory() as db:
        merchant_no = db.get(PaymentOrder, payment_id).merchant_trade_no
    payload = {
        "merchantTradeNo": merchant_no,
        "tradeNo": "trade-concurrent-1",
        "amountCents": AMOUNT,
        "status": "SUCCESS",
    }

    def worker():
        with session_factory() as db:
            return payments.handle_callback(db, "mock", payload)

    results = run_parallel([worker] * 4)
    assert any(status == "ok" for status, _ in results)

    with session_factory() as db:
        assert db.scalar(select(func.count(PaymentCallback.id))) == 1
        assert db.get(PaymentOrder, payment_id).status == pay.PAYMENT_PAID
        order = db.get(Order, order_id)
        assert order.status == states.ORDER_WAIT_SERVICE
        assert order.payment_status == pay.PAYMENT_PAID
        paid = db.scalars(
            select(PaymentOrder).where(PaymentOrder.order_id == order_id)
        ).all()
        assert len(paid) == 1


def test_concurrent_refunds_never_exceed_balance(engine, session_factory):
    order_id = make_order(session_factory, status=states.ORDER_WAIT_SERVICE)
    payment_id = make_payment(session_factory, order_id, status=pay.PAYMENT_PAID)

    def worker():
        with session_factory() as db:
            order = db.get(Order, order_id)
            refund = payments.refund_order(db, order, 12000, "并发退款测试")
            db.commit()
            return refund.id if refund else None

    results = run_parallel([worker] * 4)
    successes = [value for status, value in results if status == "ok" and value]
    assert len(successes) == 1, f"只能有一笔退款成功：{results}"

    with session_factory() as db:
        total = db.scalar(select(func.coalesce(func.sum(Refund.amount_cents), 0)))
        assert total <= AMOUNT
        assert db.get(PaymentOrder, payment_id).status == pay.PAYMENT_PARTIALLY_REFUNDED


def test_job_lock_only_one_holder(engine, monkeypatch):
    from types import SimpleNamespace

    from app.core import locks

    monkeypatch.setattr(
        locks, "get_settings", lambda: SimpleNamespace(database_url=MYSQL_URL)
    )
    monkeypatch.setattr(locks, "engine", engine)
    holders = []

    def worker():
        with job_lock() as acquired:
            if acquired:
                holders.append(True)
                import time

                time.sleep(0.5)

    results = run_parallel([worker, worker])
    assert len(holders) == 1, f"同一时刻只能有一个任务实例持锁：{results}"


def test_concurrent_accept_single_winner(engine, session_factory):
    order_id = make_order(session_factory, status=states.ORDER_WAIT_PROVIDER)

    def accept(guide_user: str):
        with session_factory() as db:
            user = db.get(User, guide_user)
            order_service.accept_order(db, user, order_id)
            db.commit()
            return guide_user

    results = run_parallel(
        [lambda: accept("u_guide1"), lambda: accept("u_guide2")]
    )
    successes = [value for status, value in results if status == "ok"]
    assert len(successes) == 1, f"只能有一个陪诊师接单：{results}"

    with session_factory() as db:
        assert db.get(Order, order_id).status == states.ORDER_WAIT_PAYMENT
        assignments = db.scalars(
            select(ProviderAssignment).where(ProviderAssignment.order_id == order_id)
        ).all()
        assert len(assignments) == 1


def test_timeout_close_vs_late_callback(engine, session_factory):
    order_id = make_order(
        session_factory,
        status=states.ORDER_WAIT_PAYMENT,
        pay_deadline_at=utcnow() - timedelta(minutes=5),
    )
    payment_id = make_payment(session_factory, order_id)
    with session_factory() as db:
        merchant_no = db.get(PaymentOrder, payment_id).merchant_trade_no
    payload = {
        "merchantTradeNo": merchant_no,
        "tradeNo": "trade-late-race",
        "amountCents": AMOUNT,
        "status": "SUCCESS",
    }

    def close():
        with session_factory() as db:
            return payments.close_expired_orders(db, utcnow())

    def pay_cb():
        with session_factory() as db:
            return payments.handle_callback(db, "mock", payload)

    run_parallel([close, pay_cb])

    with session_factory() as db:
        order = db.get(Order, order_id)
        refunds = db.scalars(select(Refund).where(Refund.order_id == order_id)).all()
        assert order.status in (states.ORDER_CANCELLED, states.ORDER_WAIT_SERVICE)
        if order.status == states.ORDER_CANCELLED:
            assert refunds, "关闭后到账必须自动退款"
            assert order.payment_status in (pay.PAYMENT_REFUNDED, pay.PAYMENT_REFUND_PENDING)
        else:
            assert order.payment_status == pay.PAYMENT_PAID
            assert not refunds


def test_completion_and_auto_confirm_settle_once(engine, session_factory):
    order_id = make_order(
        session_factory,
        status=states.ORDER_PENDING_CONFIRM,
        guide_id="g1",
        guide_name="g1",
        payment_status=pay.PAYMENT_PAID,
        paid_at=utcnow(),
    )
    with session_factory() as db:
        db.add(
            OrderEvent(
                id="evt_old",
                order_id=order_id,
                title="陪诊师提交完成",
                at=utcnow() - timedelta(hours=30),
                event_type="completion_submitted",
            )
        )
        db.commit()

    def confirm():
        with session_factory() as db:
            owner = db.get(User, "u_owner")
            order_service.confirm_completion(db, owner, order_id)
            return "confirmed"

    def auto():
        with session_factory() as db:
            return order_service.auto_confirm_completions(db)

    results = run_parallel([confirm, auto])
    assert any(status == "ok" for status, _ in results)

    with session_factory() as db:
        assert db.get(Order, order_id).status == states.ORDER_COMPLETED
        settlements = db.scalars(
            select(ProviderSettlement).where(ProviderSettlement.order_id == order_id)
        ).all()
        assert len(settlements) == 1, f"只能生成一条结算：{results}"


def test_complaint_blocks_settlement_payout(engine, session_factory):
    order_id = make_order(
        session_factory,
        status=states.ORDER_PENDING_CONFIRM,
        guide_id="g1",
        guide_name="g1",
        payment_status=pay.PAYMENT_PAID,
        paid_at=utcnow(),
    )
    with session_factory() as db:
        db.add(
            OrderComplaint(
                id="c1",
                order_id=order_id,
                applicant_id="u_owner",
                complaint_type="fee",
                description="并发场景：投诉与结算同时发生",
                status="PENDING",
            )
        )
        order = db.get(Order, order_id)
        order.settlement_status = "PAUSED_DISPUTE"
        db.commit()

    with session_factory() as db:
        order = db.get(Order, order_id)
        result = settlement.settle_on_completion(db, order)
        db.commit()
        # 已暂停结算的订单不应生成结算账本
        assert result is None
        assert order.settlement_status in ("PAUSED_DISPUTE", "SETTLEMENT_BLOCKED")
        assert (
            db.scalar(
                select(func.count(ProviderSettlement.id)).where(
                    ProviderSettlement.order_id == order_id
                )
            )
            == 0
        )
