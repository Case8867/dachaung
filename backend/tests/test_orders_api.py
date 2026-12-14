from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core import states
from app.core.database import SessionLocal
from app.core.security import utcnow
from app.models import Order
from app.services.payments import close_expired_orders
from tests.support import (
    BASE,
    accept,
    arrived,
    auth,
    completed_order,
    create_order,
    create_payload,
    finish,
    make_actors,
    pay,
)


@pytest.fixture
def actors() -> dict:
    return make_actors(
        [
            ("owner", "usr_order_owner", "user"),
            ("family", "usr_order_family", "user"),
            ("guide", "usr_order_guide1", "guide", "guide_001"),
            ("other_guide", "usr_order_guide2", "guide", "guide_002"),
        ]
    )


def test_order_lifecycle_with_payment_and_completion(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"])
    assert order["status"] == states.ORDER_WAIT_PROVIDER
    assert order["amountCents"] == 19900
    assert order["packageId"] == "pkg_normal"
    assert order["packageName"] == "普通门诊陪诊"
    assert order["paymentStatus"] == "UNPAID"
    assert order["patientName"] == "本人"
    assert order["serviceItems"][0] == "约定地点见面"
    assert order["actions"]["canPay"] is False
    assert len(order["events"]) == 1
    order_id = order["id"]

    available = client.get(f"{BASE}/orders/available", headers=auth(actors["guide"]))
    public = next(item for item in available.json()["data"] if item["id"] == order_id)
    assert set(public) == {
        "id", "hospitalId", "hospital", "city", "department", "visitAt",
        "packageName", "amountCents", "serviceItems", "status", "events",
    }
    assert public["events"] == []
    assert public["packageName"] == "普通门诊陪诊"

    accepted = accept(client, actors["guide"], order_id)
    assert accepted["status"] == states.ORDER_WAIT_PAYMENT
    assert accepted["guideId"] == "guide_001"
    assert accepted["payDeadlineAt"]
    owner_view = client.get(f"{BASE}/orders/{order_id}", headers=auth(actors["owner"])).json()["data"]
    assert owner_view["actions"]["canPay"] is True
    assert owner_view["actions"]["canCancel"] is True

    conflict = client.post(
        f"{BASE}/orders/{order_id}/accept", headers=auth(actors["other_guide"])
    )
    assert conflict.status_code == 409

    paid = pay(client, actors["owner"], order_id)
    assert paid["status"] == states.ORDER_WAIT_SERVICE
    assert paid["paymentStatus"] == "PAID"
    assert paid["paidAt"]

    serving = arrived(client, actors["guide"], order_id)
    assert serving["status"] == states.ORDER_IN_SERVICE
    assert serving["events"][-1]["type"] == "arrived_hospital"
    assert serving["events"][-1]["latitude"] == 39.91

    pending = finish(client, actors["guide"], order_id)
    assert pending["status"] == states.ORDER_PENDING_CONFIRM
    owner_pending = client.get(
        f"{BASE}/orders/{order_id}", headers=auth(actors["owner"])
    ).json()["data"]
    assert owner_pending["actions"]["canConfirmCompletion"] is True

    review_early = client.post(
        f"{BASE}/orders/{order_id}/review", json={"rating": 5}, headers=auth(actors["owner"])
    )
    assert review_early.status_code == 409

    confirmed = client.post(
        f"{BASE}/orders/{order_id}/completion-confirm", headers=auth(actors["owner"])
    )
    assert confirmed.status_code == 200, confirmed.text
    data = confirmed.json()["data"]
    assert data["status"] == states.ORDER_COMPLETED
    assert data["settlementStatus"] == "SETTLEMENT_INITIATED"
    assert data["completedAt"]

    review = client.post(
        f"{BASE}/orders/{order_id}/review",
        json={"rating": 2, "content": ""},
        headers=auth(actors["owner"]),
    )
    assert review.status_code == 200, review.text
    assert review.json()["data"]["review"] == {"rating": 2, "content": ""}

    repeated = client.post(
        f"{BASE}/orders/{order_id}/review",
        json={"rating": 5, "content": "再来一次"},
        headers=auth(actors["owner"]),
    )
    assert repeated.status_code == 409


def test_order_validation(client: TestClient, actors: dict):
    bad_department = client.post(
        f"{BASE}/orders",
        json=create_payload(department="不存在的科室"),
        headers=auth(actors["owner"]),
    )
    assert bad_department.status_code == 422

    past = client.post(
        f"{BASE}/orders",
        json=create_payload(visitAt="2020-01-01 09:00"),
        headers=auth(actors["owner"]),
    )
    assert past.status_code == 422

    custom_empty = client.post(
        f"{BASE}/orders",
        json=create_payload(meeting={"type": "custom", "detail": "   "}),
        headers=auth(actors["owner"]),
    )
    assert custom_empty.status_code == 422

    missing_package = client.post(
        f"{BASE}/orders",
        json={key: value for key, value in create_payload().items() if key != "packageId"},
        headers=auth(actors["owner"]),
    )
    assert missing_package.status_code == 422

    unknown_package = client.post(
        f"{BASE}/orders", json=create_payload(packageId="pkg_unknown"), headers=auth(actors["owner"])
    )
    assert unknown_package.status_code == 422

    bad_registration = client.post(
        f"{BASE}/orders",
        json=create_payload(registrationStatus="SOMETHING"),
        headers=auth(actors["owner"]),
    )
    assert bad_registration.status_code == 422

    unauthorized = client.post(
        f"{BASE}/orders",
        json=create_payload(patientId="usr_order_family"),
        headers=auth(actors["owner"]),
    )
    assert unauthorized.status_code == 403

    by_guide = client.post(
        f"{BASE}/orders", json=create_payload(), headers=auth(actors["guide"])
    )
    assert by_guide.status_code == 403


def test_consents_and_registration_status_are_persisted(client: TestClient, actors: dict):
    order = create_order(
        client,
        actors["owner"],
        registrationStatus="BOOKED",
        providerUploadConsent=True,
        medicationPickupConsent=True,
        summaryShareConsent=True,
        departureAddress="宜昌市西陵区某小区",
        patientNeeds="需要轮椅",
    )
    assert order["registrationStatus"] == "BOOKED"
    assert order["providerUploadConsent"] is True
    assert order["medicationPickupConsent"] is True
    assert order["summaryShareConsent"] is True
    assert order["departureAddress"] == "宜昌市西陵区某小区"
    assert order["patientNeeds"] == "需要轮椅"


def test_cancel_unpaid_and_paid(client: TestClient, actors: dict):
    free = create_order(client, actors["owner"])
    cancelled = client.post(
        f"{BASE}/orders/{free['id']}/cancel", json={"reason": "临时有事"}, headers=auth(actors["owner"])
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["data"]["status"] == states.ORDER_CANCELLED
    assert cancelled.json()["data"]["paymentStatus"] == "UNPAID"

    again = client.post(
        f"{BASE}/orders/{free['id']}/cancel", json={}, headers=auth(actors["owner"])
    )
    assert again.status_code == 409

    paid = create_order(client, actors["owner"])
    accept(client, actors["guide"], paid["id"])
    pay(client, actors["owner"], paid["id"])
    refunded = client.post(
        f"{BASE}/orders/{paid['id']}/cancel", json={"reason": "行程变化"}, headers=auth(actors["owner"])
    )
    assert refunded.status_code == 200
    data = refunded.json()["data"]
    assert data["status"] == states.ORDER_CANCELLED
    assert data["paymentStatus"] == "REFUNDED"
    assert data["settlementStatus"] == "REFUNDED"

    guide_cancel = client.post(
        f"{BASE}/orders/{paid['id']}/cancel", json={}, headers=auth(actors["guide"])
    )
    assert guide_cancel.status_code in (403, 409)


def test_unpaid_order_is_closed_after_two_hours(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])
    with SessionLocal() as db:
        closed = close_expired_orders(db, utcnow() + timedelta(hours=3))
        assert closed == 1
        row = db.get(Order, order["id"])
        assert row.status == states.ORDER_CANCELLED
        assert row.settlement_status == "CLOSED_UNPAID"

    detail = client.get(f"{BASE}/orders/{order['id']}", headers=auth(actors["owner"])).json()["data"]
    assert detail["status"] == states.ORDER_CANCELLED
    assert detail["events"][-1]["type"] == "payment_timeout"


def test_completed_order_requires_confirmation_for_review(client: TestClient, actors: dict):
    order = completed_order(client, actors)
    assert order["status"] == states.ORDER_COMPLETED
    detail = client.get(f"{BASE}/orders/{order['id']}", headers=auth(actors["owner"]))
    assert detail.json()["data"]["actions"]["canReview"] is True


def test_orders_require_login(client: TestClient):
    assert client.get(f"{BASE}/orders").status_code == 401
    assert client.get(f"{BASE}/orders/available").status_code == 401



def test_order_persists_the_explicitly_selected_hospital_branch(client: TestClient, actors: dict):
    order = create_order(
        client,
        actors["owner"],
        hospitalBranchId="hospital_pumch_bj_main",
    )
    assert order["hospitalId"] == "hospital_pumch_bj"
    assert order["hospitalBranchId"] == "hospital_pumch_bj_main"
    assert order["hospitalBranchName"] == "本部"
    assert order.get("hospitalLocation") is None


def test_order_rejects_branch_that_belongs_to_another_hospital(client: TestClient, actors: dict):
    response = client.post(
        f"{BASE}/orders",
        json=create_payload(hospitalBranchId="hospital_tongren_bj_main"),
        headers=auth(actors["owner"]),
    )
    assert response.status_code == 422, response.text
