"""M7.2.6：多笔支付全额退款、客服协调取消、售后恢复、追偿与争议结算。"""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.security import digest_token, new_token, utcnow
from app.models import Order, PaymentOrder, ProviderSettlement, Refund, User
from app.models import payment as pay
from app.models import Session as UserSession
from app.services import payments
from tests.support import (
    BASE,
    accept,
    arrived,
    auth,
    completed_order,
    create_order,
    make_actors,
    pay as pay_order,
)


def _staff(db, user_id: str, role: str) -> str:
    user = User(id=user_id, name="员工" + role, role="user", staff_role=role)
    db.add(user)
    db.flush()
    token = new_token()
    db.add(
        UserSession(
            token_digest=digest_token(token),
            user_id=user.id,
            expires_at=utcnow() + timedelta(hours=2),
        )
    )
    db.commit()
    return token


@pytest.fixture
def actors() -> dict:
    tokens = make_actors(
        [
            ("owner", "usr_rf_owner", "user"),
            ("guide", "usr_rf_guide", "guide", "guide_001"),
        ]
    )
    with SessionLocal() as db:
        tokens["finance"] = _staff(db, "usr_rf_finance", "finance")
        tokens["support"] = _staff(db, "usr_rf_support", "support")
    return tokens


def upgrade(client: TestClient, token: str, order_id: str) -> dict:
    payment = client.post(f"{BASE}/orders/{order_id}/upgrade", headers=auth(token))
    assert payment.status_code == 200, payment.text
    data = payment.json()["data"]
    cb = client.post(
        f"{BASE}/payments/callback/mock", json=data["mockCallback"], headers=auth(token)
    )
    assert cb.status_code == 200, cb.text
    return data


def paid_with_upgrade(client: TestClient, actors: dict) -> dict:
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])
    pay_order(client, actors["owner"], order["id"])
    arrived(client, actors["guide"], order["id"])
    upgrade(client, actors["owner"], order["id"])
    return client.get(f"{BASE}/orders/{order['id']}", headers=auth(actors["owner"])).json()["data"]


# ---------- 退款 ----------


def test_single_payment_full_refund_via_cancel(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])
    pay_order(client, actors["owner"], order["id"])
    resp = client.post(
        f"{BASE}/orders/{order['id']}/cancel",
        json={"reason": "行程取消"},
        headers=auth(actors["owner"]),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["paymentStatus"] == "REFUNDED"
    with SessionLocal() as db:
        refunds = db.scalars(select(Refund).where(Refund.order_id == order["id"])).all()
        assert len(refunds) == 1
        assert refunds[0].amount_cents == 19900


def test_base_plus_upgrade_refunded_on_provider_default_cancel(
    client: TestClient, actors: dict
):
    order = paid_with_upgrade(client, actors)
    assert order["upgradeAmountCents"] == 20000

    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        row.late_stage = 3
        db.commit()

    rematch = client.post(f"{BASE}/orders/{order['id']}/rematch", headers=auth(actors["owner"]))
    assert rematch.status_code == 200, rematch.text

    cancelled = client.post(
        f"{BASE}/orders/{order['id']}/cancel",
        json={"reason": "陪诊师违约取消"},
        headers=auth(actors["owner"]),
    )
    assert cancelled.status_code == 200, cancelled.text
    data = cancelled.json()["data"]
    assert data["status"] == "CANCELLED"
    assert data["paymentStatus"] == "REFUNDED"

    with SessionLocal() as db:
        refunds = db.scalars(select(Refund).where(Refund.order_id == order["id"])).all()
        # 原套餐 19900 + 升级差价 20000，各一笔，关联不同支付单
        assert len(refunds) == 2
        assert sum(r.amount_cents for r in refunds) == 39900
        assert len({r.payment_id for r in refunds}) == 2
        row = db.get(Order, order["id"])
        assert row.refund_cents == 39900


def test_multiple_paid_records_all_refunded(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])
    pay_order(client, actors["owner"], order["id"])
    # 直接在库内追加两笔已支付升级差价，验证逐笔退款
    with SessionLocal() as db:
        for idx, amount in ((1, 3000), (2, 2000)):
            db.add(
                PaymentOrder(
                    id=f"pay_multi_{idx}",
                    order_id=order["id"],
                    payer_user_id=actors["owner"],
                    payment_type=pay.PAYMENT_UPGRADE,
                    amount_cents=amount,
                    channel="mock",
                    merchant_trade_no=f"multi-{idx}-{order['id']}",
                    idempotency_key=f"multi:{idx}:{order['id']}",
                    status=pay.PAYMENT_PAID,
                    paid_at=utcnow(),
                )
            )
        db.commit()

    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        summary = payments.refund_order_full(db, row, "多笔支付退款")
        db.commit()
        assert summary["fullyRefunded"] is True
        assert summary["paidTotalCents"] == 19900 + 3000 + 2000
        assert len(summary["refunds"]) == 3


def test_partial_success_keeps_progress_and_not_fully_refunded(
    client: TestClient, actors: dict, monkeypatch
):
    order = paid_with_upgrade(client, actors)

    class HalfChannel:
        name = "mock"
        calls = 0

        def refund(self, payment, amount_cents):
            HalfChannel.calls += 1
            if HalfChannel.calls == 1:
                return {"status": "SUCCESS", "refundNo": "r-ok"}
            return {"status": "PROCESSING", "refundNo": "r-pending"}

    monkeypatch.setattr(payments, "_channel", lambda: HalfChannel())
    resp = client.post(
        f"{BASE}/admin/orders/{order['id']}/refunds",
        json={"amountCents": 39900, "reason": "两笔支付退款测试"},
        headers=auth(actors["finance"]),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()["data"]
    assert body["fullyRefunded"] is False
    assert body["pendingCents"] > 0
    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        assert row.payment_status in ("REFUND_PENDING", "PARTIALLY_REFUNDED")
        assert row.status != "CANCELLED"


def test_one_refund_failure_is_recorded_not_success(
    client: TestClient, actors: dict, monkeypatch
):
    order = paid_with_upgrade(client, actors)

    class FailSecond:
        name = "mock"
        calls = 0

        def refund(self, payment, amount_cents):
            FailSecond.calls += 1
            if FailSecond.calls == 1:
                return {"status": "SUCCESS", "refundNo": "r-ok"}
            raise RuntimeError("second failed")

    monkeypatch.setattr(payments, "_channel", lambda: FailSecond())
    resp = client.post(
        f"{BASE}/admin/orders/{order['id']}/refunds",
        json={"amountCents": 39900, "reason": "第二笔渠道失败"},
        headers=auth(actors["finance"]),
    )
    assert resp.status_code == 502
    with SessionLocal() as db:
        statuses = sorted(
            r.status for r in db.scalars(select(Refund).where(Refund.order_id == order["id"]))
        )
        assert "REFUNDED" in statuses and "REFUND_FAILED" in statuses


def test_over_refund_and_duplicate_refund_rejected(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])
    pay_order(client, actors["owner"], order["id"])
    first = client.post(
        f"{BASE}/admin/orders/{order['id']}/refunds",
        json={"amountCents": 19900, "reason": "全额退款处理"},
        headers=auth(actors["finance"]),
    )
    assert first.status_code == 200, first.text
    again = client.post(
        f"{BASE}/admin/orders/{order['id']}/refunds",
        json={"amountCents": 100, "reason": "重复退款请求"},
        headers=auth(actors["finance"]),
    )
    assert again.status_code == 422


def test_partial_then_again_refund(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])
    pay_order(client, actors["owner"], order["id"])
    first = client.post(
        f"{BASE}/admin/orders/{order['id']}/refunds",
        json={"amountCents": 10000, "reason": "部分退款一"},
        headers=auth(actors["finance"]),
    )
    assert first.status_code == 200
    second = client.post(
        f"{BASE}/admin/orders/{order['id']}/refunds",
        json={"amountCents": 9900, "reason": "部分退款二"},
        headers=auth(actors["finance"]),
    )
    assert second.status_code == 200
    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        assert row.payment_status == "REFUNDED"
        assert sum(
            r.amount_cents for r in db.scalars(select(Refund).where(Refund.order_id == order["id"]))
        ) == 19900


# ---------- 客服协调取消 ----------


def _enter_rematch_timeout(client: TestClient, actors: dict) -> dict:
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])
    pay_order(client, actors["owner"], order["id"])
    arrived(client, actors["guide"], order["id"])
    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        row.late_stage = 3
        db.commit()
    assert client.post(f"{BASE}/orders/{order['id']}/rematch", headers=auth(actors["owner"])).status_code == 200
    from app.services import late

    with SessionLocal() as db:
        late.rematch_timeouts(db, utcnow() + timedelta(minutes=30))
        db.commit()
        row = db.get(Order, order["id"])
        assert row.status == "AFTERSALE"
        assert row.aftersale_source == "rematch_timeout"
        assert row.pre_aftersale_status == "WAIT_PROVIDER"
    return client.get(f"{BASE}/orders/{order['id']}", headers=auth(actors["owner"])).json()["data"]


def test_patient_cancels_during_cs_coordination(client: TestClient, actors: dict):
    order = _enter_rematch_timeout(client, actors)
    cancelled = client.post(
        f"{BASE}/orders/{order['id']}/cancel",
        json={"reason": "不等了，直接取消"},
        headers=auth(actors["owner"]),
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["data"]["status"] == "CANCELLED"
    assert cancelled.json()["data"]["paymentStatus"] == "REFUNDED"
    # 重复取消 409
    again = client.post(
        f"{BASE}/orders/{order['id']}/cancel",
        json={"reason": "重复取消"},
        headers=auth(actors["owner"]),
    )
    assert again.status_code == 409


def test_cancel_then_timeout_job_does_not_reactivate(client: TestClient, actors: dict):
    order = _enter_rematch_timeout(client, actors)
    client.post(
        f"{BASE}/orders/{order['id']}/cancel",
        json={"reason": "取消"},
        headers=auth(actors["owner"]),
    )
    from app.services import late

    with SessionLocal() as db:
        handled = late.rematch_timeouts(db, utcnow() + timedelta(hours=2))
        db.commit()
        assert handled == 0
        assert db.get(Order, order["id"]).status == "CANCELLED"


def test_complaint_aftersale_cannot_be_cancelled_by_patient(client: TestClient, actors: dict):
    order = completed_order(client, actors)
    client.post(
        f"{BASE}/orders/{order['id']}/complaints",
        json={"complaintType": "fee", "description": "费用有疑问需要核查"},
        headers=auth(actors["owner"]),
    )
    resp = client.post(
        f"{BASE}/orders/{order['id']}/cancel",
        json={"reason": "想取消"},
        headers=auth(actors["owner"]),
    )
    assert resp.status_code == 409


# ---------- 售后恢复与投诉幂等 ----------


def test_resolve_aftersale_without_complaint(client: TestClient, actors: dict):
    order = _enter_rematch_timeout(client, actors)
    resumed = client.post(
        f"{BASE}/admin/orders/{order['id']}/aftersale/resolve",
        json={"orderOutcome": "resume", "result": "客服协调后继续匹配"},
        headers=auth(actors["support"]),
    )
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["data"]["status"] == "WAIT_PROVIDER"
    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        assert row.rematch_at is None
        assert row.cs_handoff_at is None


def test_missing_pre_status_refuses_resume(client: TestClient, actors: dict):
    order = _enter_rematch_timeout(client, actors)
    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        row.pre_aftersale_status = ""
        db.commit()
    resp = client.post(
        f"{BASE}/admin/orders/{order['id']}/aftersale/resolve",
        json={"orderOutcome": "resume", "result": "尝试恢复订单"},
        headers=auth(actors["support"]),
    )
    assert resp.status_code == 409


def test_refunded_order_cannot_resume(client: TestClient, actors: dict):
    order = _enter_rematch_timeout(client, actors)
    client.post(
        f"{BASE}/admin/orders/{order['id']}/refunds",
        json={"amountCents": 19900, "reason": "全额退款处理"},
        headers=auth(actors["finance"]),
    )
    resp = client.post(
        f"{BASE}/admin/orders/{order['id']}/aftersale/resolve",
        json={"orderOutcome": "resume", "result": "尝试恢复履约"},
        headers=auth(actors["support"]),
    )
    assert resp.status_code == 409


def test_complaint_resolve_is_idempotent(client: TestClient, actors: dict):
    order = completed_order(client, actors)
    complaint = client.post(
        f"{BASE}/orders/{order['id']}/complaints",
        json={"complaintType": "late", "description": "陪诊师迟到较久"},
        headers=auth(actors["owner"]),
    ).json()["data"]
    payload = {"status": "rejected", "result": "核实后不成立，恢复订单", "orderOutcome": "resume"}
    first = client.post(
        f"{BASE}/admin/complaints/{complaint['id']}/resolve",
        json=payload,
        headers=auth(actors["support"]),
    )
    assert first.status_code == 200, first.text
    second = client.post(
        f"{BASE}/admin/complaints/{complaint['id']}/resolve",
        json=payload,
        headers=auth(actors["support"]),
    )
    assert second.status_code == 409


# ---------- 出款后退款追偿 ----------


def test_refund_after_payout_creates_recovery_and_is_idempotent(
    client: TestClient, actors: dict
):
    order = completed_order(client, actors)
    with SessionLocal() as db:
        settlement = db.scalar(
            select(ProviderSettlement).where(ProviderSettlement.order_id == order["id"])
        )
        settlement_id = settlement.id
        gross, net = settlement.gross_cents, settlement.net_cents
    paid = client.post(
        f"{BASE}/admin/settlements/{settlement_id}/payout",
        json={"payoutRef": "BANK-R-001"},
        headers=auth(actors["finance"]),
    )
    assert paid.status_code == 200

    refund = client.post(
        f"{BASE}/admin/orders/{order['id']}/refunds",
        json={"amountCents": 5000, "reason": "出款后退款"},
        headers=auth(actors["finance"]),
    )
    assert refund.status_code == 200, refund.text

    rows = client.get(f"{BASE}/admin/recoveries", headers=auth(actors["finance"])).json()["data"]
    assert len(rows) == 1
    expected = 5000 * net // gross
    assert rows[0]["amountCents"] == expected
    assert rows[0]["status"] == "PENDING"

    recovered = client.post(
        f"{BASE}/admin/recoveries/{rows[0]['id']}/recover",
        json={"note": "已从下次结算抵扣"},
        headers=auth(actors["finance"]),
    )
    assert recovered.status_code == 200
    again = client.post(
        f"{BASE}/admin/recoveries/{rows[0]['id']}/recover",
        json={"note": "重复"},
        headers=auth(actors["finance"]),
    )
    assert again.status_code == 409
    with SessionLocal() as db:
        row = db.get(ProviderSettlement, settlement_id)
        assert row.payout_status == "PAID"  # 原出款事实不变
        assert row.status == "REFUND_AFTER_PAYOUT"


def test_dispute_does_not_erase_paid_out_fact(client: TestClient, actors: dict):
    order = completed_order(client, actors)
    with SessionLocal() as db:
        settlement = db.scalar(
            select(ProviderSettlement).where(ProviderSettlement.order_id == order["id"])
        )
        settlement_id = settlement.id
    client.post(
        f"{BASE}/admin/settlements/{settlement_id}/payout",
        json={"payoutRef": "BANK-R-002"},
        headers=auth(actors["finance"]),
    )
    client.post(
        f"{BASE}/admin/settlements/{settlement_id}/status",
        json={"status": "SETTLED"},
        headers=auth(actors["finance"]),
    )
    complaint = client.post(
        f"{BASE}/orders/{order['id']}/complaints",
        json={"complaintType": "fee", "description": "出款后投诉费用问题"},
        headers=auth(actors["owner"]),
    ).json()["data"]
    with SessionLocal() as db:
        row = db.get(ProviderSettlement, settlement_id)
        assert row.payout_status == "PAID"
        assert row.status == "SETTLED"  # 不被争议改写为 PAUSED/INITIATED

    resolved = client.post(
        f"{BASE}/admin/complaints/{complaint['id']}/resolve",
        json={"status": "rejected", "result": "费用无误投诉不成立", "orderOutcome": "resume"},
        headers=auth(actors["support"]),
    )
    assert resolved.status_code == 200, resolved.text
    with SessionLocal() as db:
        row = db.get(ProviderSettlement, settlement_id)
        assert row.payout_status == "PAID" and row.status == "SETTLED"
