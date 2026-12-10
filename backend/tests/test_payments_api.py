from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core import states
from app.core.database import SessionLocal
from app.core.security import utcnow
from app.models import Order, PaymentOrder, Refund
from app.services import payments
from app.services.payment_channel import MockChannel
from tests.support import BASE, accept, auth, create_order, make_actors, pay


@pytest.fixture
def actors() -> dict:
    return make_actors(
        [
            ("owner", "usr_pay_owner", "user"),
            ("family", "usr_pay_family", "user"),
            ("other", "usr_pay_other", "user"),
            ("guide", "usr_pay_guide", "guide", "guide_001"),
        ]
    )


def accepted_order(client: TestClient, actors: dict) -> dict:
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])
    return order


def test_mock_payment_is_idempotent_and_callback_is_unique(client: TestClient, actors: dict):
    order = accepted_order(client, actors)

    first = client.post(f"{BASE}/orders/{order['id']}/payments", headers=auth(actors["owner"]))
    assert first.status_code == 200, first.text
    payment = first.json()["data"]
    assert payment["mock"] is True
    assert payment["amountCents"] == 19900

    second = client.post(f"{BASE}/orders/{order['id']}/payments", headers=auth(actors["owner"]))
    assert second.json()["data"]["paymentId"] == payment["paymentId"]

    status = client.get(
        f"{BASE}/orders/{order['id']}/payment-status", headers=auth(actors["owner"])
    ).json()["data"]
    assert status["paymentStatus"] == "PAYING"
    assert status["remainingSeconds"] > 0
    assert status["orderStatus"] == states.ORDER_WAIT_PAYMENT

    callback_body = payment["mockCallback"]
    handled = client.post(
        f"{BASE}/payments/callback/mock",
        json=callback_body,
        headers=auth(actors["owner"]),
    )
    assert handled.json()["data"] == {"handled": True, "paid": True}

    duplicate = client.post(
        f"{BASE}/payments/callback/mock",
        json=callback_body,
        headers=auth(actors["owner"]),
    )
    assert duplicate.json()["data"]["duplicate"] is True

    detail = client.get(f"{BASE}/orders/{order['id']}", headers=auth(actors["owner"])).json()["data"]
    assert detail["status"] == states.ORDER_WAIT_SERVICE
    assert detail["paymentStatus"] == "PAID"

    with SessionLocal() as db:
        assert db.query(PaymentOrder).filter_by(order_id=order["id"]).count() == 1


def test_callback_rejects_wrong_amount_and_missing_payment(client: TestClient, actors: dict):
    order = accepted_order(client, actors)
    payment = client.post(
        f"{BASE}/orders/{order['id']}/payments", headers=auth(actors["owner"])
    ).json()["data"]

    # 篡改金额必须验签失败，不能伪造支付成功
    tampered = dict(payment["mockCallback"])
    tampered["amountCents"] = payment["amountCents"] + 1
    wrong = client.post(
        f"{BASE}/payments/callback/mock",
        json=tampered,
        headers=auth(actors["owner"]),
    )
    assert wrong.status_code == 400

    # 客户端自报 verified=true、无签名的回调不再被信任
    forged = client.post(
        f"{BASE}/payments/callback/mock",
        json={
            "merchantTradeNo": payment["merchantTradeNo"],
            "tradeNo": "mocktrade-forged",
            "amountCents": payment["amountCents"],
            "status": "SUCCESS",
            "verified": True,
        },
        headers=auth(actors["owner"]),
    )
    assert forged.status_code == 400

    # 签名合法但支付单不存在 → 404
    unknown_body = {
        "merchantTradeNo": "not-exist",
        "tradeNo": "mocktrade-unknown",
        "amountCents": 100,
        "status": "SUCCESS",
    }
    unknown_body["sign"] = MockChannel.sign("not-exist", "mocktrade-unknown", 100, "SUCCESS")
    unknown = client.post(
        f"{BASE}/payments/callback/mock",
        json=unknown_body,
        headers=auth(actors["owner"]),
    )
    assert unknown.status_code == 404


def test_family_pay_requires_permission_and_expires(client: TestClient, actors: dict):
    order = accepted_order(client, actors)

    denied = client.post(
        f"{BASE}/family-payment-requests/{'none'}/pay", headers=auth(actors["family"])
    )
    assert denied.status_code == 404

    create = client.post(
        f"{BASE}/orders/{order['id']}/family-payment-requests",
        json={"payerUserId": "usr_pay_family"},
        headers=auth(actors["owner"]),
    )
    assert create.status_code == 403, create.text

    # 授予代付权限后可以发起
    profile = client.get(f"{BASE}/patients", headers=auth(actors["owner"])).json()["data"][0]
    granted = client.post(
        f"{BASE}/patients/{profile['id']}/authorizations",
        json={
            "granteeUserId": "usr_pay_family",
            "permissionCode": "FAMILY_ORDER_PAY",
        },
        headers=auth(actors["owner"]),
    )
    assert granted.status_code == 200

    created = client.post(
        f"{BASE}/orders/{order['id']}/family-payment-requests",
        json={"payerUserId": "usr_pay_family"},
        headers=auth(actors["owner"]),
    )
    assert created.status_code == 200, created.text
    request_data = created.json()["data"]

    pending = client.get(
        f"{BASE}/orders/{order['id']}/family-payment-request", headers=auth(actors["owner"])
    ).json()["data"]
    assert pending["id"] == request_data["id"]
    assert pending["payerName"] == "用户family"

    stranger_pay = client.post(
        f"{BASE}/family-payment-requests/{request_data['id']}/pay",
        headers=auth(actors["other"]),
    )
    assert stranger_pay.status_code == 403

    with SessionLocal() as db:
        expired = payments.expire_family_requests(db, utcnow() + timedelta(minutes=31))
        assert expired == 1

    late = client.post(
        f"{BASE}/family-payment-requests/{request_data['id']}/pay",
        headers=auth(actors["family"]),
    )
    assert late.status_code == 409


def test_family_pays_order(client: TestClient, actors: dict):
    order = accepted_order(client, actors)
    profile = client.get(f"{BASE}/patients", headers=auth(actors["owner"])).json()["data"][0]
    client.post(
        f"{BASE}/patients/{profile['id']}/authorizations",
        json={"granteeUserId": "usr_pay_family", "permissionCode": "FAMILY_ORDER_PAY"},
        headers=auth(actors["owner"]),
    )
    paid = pay(
        client,
        actors["owner"],
        order["id"],
        payer="usr_pay_family",
        payer_token=actors["family"],
    )
    assert paid["status"] == states.ORDER_WAIT_SERVICE
    assert paid["paymentStatus"] == "PAID"


def test_late_callback_after_cancel_creates_refund(client: TestClient, actors: dict):
    order = accepted_order(client, actors)
    payment = client.post(
        f"{BASE}/orders/{order['id']}/payments", headers=auth(actors["owner"])
    ).json()["data"]

    cancelled = client.post(
        f"{BASE}/orders/{order['id']}/cancel", json={"reason": "临时取消"}, headers=auth(actors["owner"])
    )
    assert cancelled.status_code == 200

    late = client.post(
        f"{BASE}/payments/callback/mock",
        json=payment["mockCallback"],
        headers=auth(actors["owner"]),
    )
    assert late.status_code == 200
    assert late.json()["data"]["late"] is True

    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        assert row.status == states.ORDER_CANCELLED
        refund = db.query(Refund).filter_by(order_id=order["id"]).one()
        assert refund.amount_cents == payment["amountCents"]
        assert refund.reason.startswith("订单已关闭")


def test_payment_requires_login_and_ownership(client: TestClient, actors: dict):
    assert client.post(f"{BASE}/orders/whatever/payments").status_code == 401
    order = accepted_order(client, actors)
    blocked = client.post(f"{BASE}/orders/{order['id']}/payments", headers=auth(actors["other"]))
    assert blocked.status_code == 403
