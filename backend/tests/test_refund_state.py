"""退款状态机：申请 ≠ 成功；只有渠道确认才 REFUNDED。"""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import digest_token, new_token, utcnow
from app.models import Order, PaymentOrder, Refund, Session as UserSession, User
from app.models import payment as pay_models
from app.services import payments
from tests.support import BASE, accept, auth, create_order, make_actors, pay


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
            ("owner", "usr_refund_owner", "user"),
            ("guide", "usr_refund_guide", "guide", "guide_001"),
        ]
    )
    with SessionLocal() as db:
        tokens["finance"] = _staff(db, "usr_refund_finance", "finance")
    return tokens


def paid_order(client: TestClient, actors: dict) -> dict:
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])
    return pay(client, actors["owner"], order["id"])


def test_successful_refund_is_confirmed_by_channel(client: TestClient, actors: dict):
    order = paid_order(client, actors)
    response = client.post(
        f"{BASE}/admin/orders/{order['id']}/refunds",
        json={"amountCents": 10000, "reason": "服务体验补偿"},
        headers=auth(actors["finance"]),
    )
    assert response.status_code == 200, response.text

    with SessionLocal() as db:
        refund = db.query(Refund).filter_by(order_id=order["id"]).one()
        assert refund.status == pay_models.PAYMENT_REFUNDED
        assert refund.confirmed_at is not None
        assert refund.channel_refund_no
        assert refund.failure_reason == ""
        row = db.get(Order, order["id"])
        assert row.payment_status == "PARTIALLY_REFUNDED"


def test_channel_failure_keeps_payment_paid_and_marks_refund_failed(
    client: TestClient, actors: dict, monkeypatch
):
    order = paid_order(client, actors)

    class BrokenChannel:
        name = "mock"

        def refund(self, payment, amount_cents):
            raise RuntimeError("channel timeout")

    monkeypatch.setattr(payments, "_channel", lambda: BrokenChannel())
    response = client.post(
        f"{BASE}/admin/orders/{order['id']}/refunds",
        json={"amountCents": 5000, "reason": "渠道异常回归"},
        headers=auth(actors["finance"]),
    )
    assert response.status_code == 502, response.text

    with SessionLocal() as db:
        refund = db.query(Refund).filter_by(order_id=order["id"]).one()
        assert refund.status == "REFUND_FAILED"
        assert "channel timeout" in refund.failure_reason
        assert refund.confirmed_at is None
        payment = db.query(PaymentOrder).filter_by(order_id=order["id"]).one()
        assert payment.status == "PAID", "渠道失败不能把支付单标成已退款"


def test_pending_refund_is_not_treated_as_refunded(
    client: TestClient, actors: dict, monkeypatch
):
    order = paid_order(client, actors)

    class SlowChannel:
        name = "mock"

        def refund(self, payment, amount_cents):
            return {"ok": True, "status": "PROCESSING", "refundNo": "r-1"}

    monkeypatch.setattr(payments, "_channel", lambda: SlowChannel())
    response = client.post(
        f"{BASE}/admin/orders/{order['id']}/refunds",
        json={"amountCents": 3000, "reason": "等待渠道确认"},
        headers=auth(actors["finance"]),
    )
    assert response.status_code == 200, response.text

    with SessionLocal() as db:
        refund = db.query(Refund).filter_by(order_id=order["id"]).one()
        assert refund.status == "REFUND_PENDING"
        assert refund.confirmed_at is None
        assert db.get(Order, order["id"]).payment_status == "REFUND_PENDING"


def test_refund_cannot_exceed_remaining_balance(client: TestClient, actors: dict):
    order = paid_order(client, actors)
    first = client.post(
        f"{BASE}/admin/orders/{order['id']}/refunds",
        json={"amountCents": 15000, "reason": "第一次部分退款"},
        headers=auth(actors["finance"]),
    )
    assert first.status_code == 200, first.text

    second = client.post(
        f"{BASE}/admin/orders/{order['id']}/refunds",
        json={"amountCents": 10000, "reason": "超过可退余额"},
        headers=auth(actors["finance"]),
    )
    assert second.status_code == 422
    assert "退款金额超过" in second.json()["message"]

    with SessionLocal() as db:
        assert db.query(Refund).filter_by(order_id=order["id"]).count() == 1
