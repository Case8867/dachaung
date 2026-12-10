import io
from datetime import timedelta

import pytest
import segno
from fastapi.testclient import TestClient

from app.core import states
from app.core.database import SessionLocal
from app.core.security import utcnow
from app.models import Order, ProviderSettlement
from app.services import late
from tests.support import (
    BASE,
    accept,
    arrived,
    auth,
    create_order,
    finish,
    make_actors,
    pay,
)


@pytest.fixture
def actors() -> dict:
    return make_actors(
        [
            ("owner", "usr_ful_owner", "user"),
            ("guide", "usr_ful_guide", "guide", "guide_001"),
            ("other_guide", "usr_ful_guide2", "guide", "guide_002"),
        ]
    )


def png_bytes() -> bytes:
    buffer = io.BytesIO()
    segno.make("pickup-receipt").save(buffer, kind="png", scale=1, border=0)
    return buffer.getvalue()


def paid_order(client: TestClient, actors: dict, guide_key: str = "guide", **overrides) -> dict:
    order = create_order(client, actors["owner"], **overrides)
    accept(client, actors[guide_key], order["id"])
    return pay(client, actors["owner"], order["id"])


def test_gps_checkin_and_manual_fallback(client: TestClient, actors: dict):
    order = paid_order(client, actors)

    missing = client.post(f"{BASE}/orders/{order['id']}/checkin", json={}, headers=auth(actors["guide"]))
    assert missing.status_code == 422

    ok = client.post(
        f"{BASE}/orders/{order['id']}/checkin",
        json={"latitude": 30.6919, "longitude": 111.2865, "accuracy": 18},
        headers=auth(actors["guide"]),
    )
    assert ok.status_code == 200, ok.text
    data = ok.json()["data"]
    assert data["status"] == states.ORDER_IN_SERVICE
    last = data["events"][-1]
    assert last["type"] == "arrived_hospital"
    assert last["latitude"] == 30.6919
    assert last["source"] == "gps"

    again = client.post(
        f"{BASE}/orders/{order['id']}/checkin",
        json={"latitude": 30.69, "longitude": 111.28},
        headers=auth(actors["guide"]),
    )
    assert again.status_code == 409

    other = paid_order(client, actors, guide_key="other_guide")
    empty_reason = client.post(
        f"{BASE}/orders/{other['id']}/checkin/manual",
        json={"reason": "   "},
        headers=auth(actors["other_guide"]),
    )
    assert empty_reason.status_code == 422

    manual = client.post(
        f"{BASE}/orders/{other['id']}/checkin/manual",
        json={"reason": "医院内无信号"},
        headers=auth(actors["other_guide"]),
    )
    assert manual.status_code == 200, manual.text
    last = manual.json()["data"]["events"][-1]
    assert last["source"] == "manual"
    assert last["abnormalReason"] == "医院内无信号"
    assert last["latitude"] is None


def test_pickup_requires_consent_and_is_submitted_once(client: TestClient, actors: dict):
    no_consent = paid_order(client, actors)
    arrived(client, actors["guide"], no_consent["id"])
    denied = client.post(
        f"{BASE}/orders/{no_consent['id']}/medication-pickup-logs",
        data={"pickupAt": "2026-12-08 10:00"},
        files={"receipt": ("receipt.png", png_bytes(), "image/png")},
        headers=auth(actors["guide"]),
    )
    assert denied.status_code == 403

    order = paid_order(
        client, actors, guide_key="other_guide", medicationPickupConsent=True
    )
    arrived(client, actors["other_guide"], order["id"])
    uploaded = client.post(
        f"{BASE}/orders/{order['id']}/medication-pickup-logs",
        data={"pickupAt": "2026-12-08 10:00"},
        files={"receipt": ("receipt.png", png_bytes(), "image/png")},
        headers=auth(actors["other_guide"]),
    )
    assert uploaded.status_code == 200, uploaded.text
    log = uploaded.json()["data"]
    assert log["hasReceipt"] is True
    assert log["receiptUrl"]

    listed = client.get(
        f"{BASE}/orders/{order['id']}/medication-pickup-logs", headers=auth(actors["owner"])
    ).json()["data"]
    assert [item["id"] for item in listed] == [log["id"]]

    duplicate = client.post(
        f"{BASE}/orders/{order['id']}/medication-pickup-logs",
        data={"pickupAt": "2026-12-08 10:00"},
        files={"receipt": ("receipt.png", png_bytes(), "image/png")},
        headers=auth(actors["other_guide"]),
    )
    assert duplicate.status_code == 409

    # 凭证图片走同一套签名 URL，签名过期/篡改都会被拒
    from urllib.parse import urlparse

    parsed = urlparse(log["receiptUrl"])
    image = client.get(parsed.path + "?" + parsed.query)
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"


def test_upgrade_quote_payment_and_settlement_gross(client: TestClient, actors: dict):
    order = paid_order(client, actors)
    arrived(client, actors["guide"], order["id"])

    quote = client.get(f"{BASE}/orders/{order['id']}/upgrade", headers=auth(actors["owner"]))
    assert quote.status_code == 200, quote.text
    data = quote.json()["data"]
    assert data["diffCents"] == 39900 - 19900
    assert data["toPackageName"] == "全程陪诊"

    payment = client.post(f"{BASE}/orders/{order['id']}/upgrade", headers=auth(actors["owner"]))
    assert payment.status_code == 200, payment.text
    payload = payment.json()["data"]
    assert payload["paymentType"] == "upgrade"
    assert payload["amountCents"] == 20000

    callback = client.post(
        f"{BASE}/payments/callback/mock",
        json=payload["mockCallback"],
        headers=auth(actors["owner"]),
    )
    assert callback.status_code == 200

    detail = client.get(f"{BASE}/orders/{order['id']}", headers=auth(actors["owner"])).json()["data"]
    assert detail["packageName"] == "全程陪诊"
    assert detail["upgradeAmountCents"] == 20000
    assert detail["status"] == states.ORDER_IN_SERVICE

    # 已升级后不能再次升级
    again = client.get(f"{BASE}/orders/{order['id']}/upgrade", headers=auth(actors["owner"]))
    assert again.status_code == 409

    finish(client, actors["guide"], order["id"])
    client.post(f"{BASE}/orders/{order['id']}/completion-confirm", headers=auth(actors["owner"]))
    with SessionLocal() as db:
        settlement = db.query(ProviderSettlement).filter_by(order_id=order["id"]).one()
        assert settlement.gross_cents == 39900


def test_cancel_after_service_started_goes_to_aftersale(client: TestClient, actors: dict):
    order = paid_order(client, actors)
    arrived(client, actors["guide"], order["id"])

    cancelled = client.post(
        f"{BASE}/orders/{order['id']}/cancel", json={"reason": "时间来不及"}, headers=auth(actors["owner"])
    )
    assert cancelled.status_code == 200, cancelled.text
    data = cancelled.json()["data"]
    assert data["status"] == states.ORDER_AFTERSALE
    assert data["settlementStatus"] == "REFUND_PENDING_MANUAL"
    assert data["cancelStage"] == "SERVICE_STARTED"
    assert data["actions"]["canRematch"] is False


def test_complaint_pauses_settlement(client: TestClient, actors: dict):
    order = paid_order(client, actors)
    arrived(client, actors["guide"], order["id"])
    finish(client, actors["guide"], order["id"])
    client.post(f"{BASE}/orders/{order['id']}/completion-confirm", headers=auth(actors["owner"]))

    created = client.post(
        f"{BASE}/orders/{order['id']}/complaints",
        json={"complaintType": "medication", "description": "药没有收到，麻烦核查取药记录"},
        headers=auth(actors["owner"]),
    )
    assert created.status_code == 200, created.text
    data = created.json()["data"]
    assert data["status"] == "PENDING"

    detail = client.get(f"{BASE}/orders/{order['id']}", headers=auth(actors["owner"])).json()["data"]
    assert detail["status"] == states.ORDER_AFTERSALE
    assert detail["settlementStatus"] == "PAUSED_DISPUTE"

    listed = client.get(
        f"{BASE}/orders/{order['id']}/complaints", headers=auth(actors["owner"])
    ).json()["data"]
    assert [item["id"] for item in listed] == [data["id"]]

    short = client.post(
        f"{BASE}/orders/{order['id']}/complaints",
        json={"complaintType": "other", "description": "差"},
        headers=auth(actors["owner"]),
    )
    assert short.status_code == 422


def test_late_stages_rematch_and_cs_handoff(client: TestClient, actors: dict):
    order = paid_order(client, actors)
    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        row.expected_meet_time = utcnow() - timedelta(minutes=11)
        db.commit()

    with SessionLocal() as db:
        assert late.late_notices(db, utcnow()) == 1
        row = db.get(Order, order["id"])
        assert row.late_stage == 1

    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        row.expected_meet_time = utcnow() - timedelta(minutes=16)
        db.commit()
        assert late.late_notices(db, utcnow()) == 1
        assert db.get(Order, order["id"]).late_stage == 2

    detail = client.get(f"{BASE}/orders/{order['id']}", headers=auth(actors["owner"])).json()["data"]
    assert detail["lateStage"] == 2
    assert detail["actions"]["canRematch"] is False

    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        row.expected_meet_time = utcnow() - timedelta(minutes=31)
        db.commit()
        assert late.late_notices(db, utcnow()) == 1
        assert db.get(Order, order["id"]).late_stage == 3

    detail = client.get(f"{BASE}/orders/{order['id']}", headers=auth(actors["owner"])).json()["data"]
    assert detail["actions"]["canRematch"] is True

    rematched = client.post(f"{BASE}/orders/{order['id']}/rematch", headers=auth(actors["owner"]))
    assert rematched.status_code == 200, rematched.text
    data = rematched.json()["data"]
    assert data["status"] == states.ORDER_WAIT_PROVIDER
    assert data["guideId"] == ""
    assert data["paymentStatus"] == "PAID"

    # 已付款订单被重新接单后直接进入待履约，不再要求二次支付
    accepted = accept(client, actors["other_guide"], order["id"])
    assert accepted["status"] == states.ORDER_WAIT_SERVICE

    # 重新匹配 15 分钟无人接单 → 转人工客服
    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        row.status = states.ORDER_WAIT_PROVIDER
        row.guide_id = ""
        row.rematch_at = utcnow() - timedelta(minutes=20)
        db.commit()
        assert late.rematch_timeouts(db, utcnow()) == 1
        row = db.get(Order, order["id"])
        assert row.status == states.ORDER_AFTERSALE
        assert row.cs_handoff_at is not None
