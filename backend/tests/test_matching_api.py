from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core import states
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.security import utcnow
from app.models import Order, ProviderInvitation
from app.services import matching
from tests.support import BASE, accept, auth, create_order, future_visit, make_actors


@pytest.fixture
def actors() -> dict:
    return make_actors(
        [
            ("owner", "usr_match_owner", "user"),
            ("guide", "usr_match_guide", "guide", "guide_001"),
            ("other_guide", "usr_match_guide2", "guide", "guide_002"),
        ]
    )


def direct_order(client: TestClient, token: str) -> dict:
    return create_order(client, token, guideId="guide_001", providerPickMode="direct")


def test_direct_order_creates_invitation_and_guide_accepts(client: TestClient, actors: dict):
    order = direct_order(client, actors["owner"])
    assert order["status"] == states.ORDER_WAIT_PROVIDER
    assert order["guideId"] == "guide_001"
    assert order["providerPickMode"] == "direct"

    with SessionLocal() as db:
        invitation = db.query(ProviderInvitation).filter_by(order_id=order["id"]).one()
        assert invitation.status == states.INVITATION_INVITED

    listed = client.get(f"{BASE}/provider-invitations", headers=auth(actors["guide"]))
    assert listed.status_code == 200, listed.text
    items = listed.json()["data"]
    assert [item["orderId"] for item in items] == [order["id"]]
    invitation_id = items[0]["id"]

    other = client.post(
        f"{BASE}/provider-invitations/{invitation_id}/accept", headers=auth(actors["other_guide"])
    )
    assert other.status_code == 403

    accepted = client.post(
        f"{BASE}/provider-invitations/{invitation_id}/accept", headers=auth(actors["guide"])
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["data"]["status"] == states.ORDER_WAIT_PAYMENT
    assert accepted.json()["data"]["payDeadlineAt"]

    with SessionLocal() as db:
        assert db.get(ProviderInvitation, invitation_id).status == states.INVITATION_ACCEPTED


def test_reject_returns_order_to_pool(client: TestClient, actors: dict):
    order = direct_order(client, actors["owner"])
    with SessionLocal() as db:
        invitation_id = db.query(ProviderInvitation).filter_by(order_id=order["id"]).one().id

    rejected = client.post(
        f"{BASE}/provider-invitations/{invitation_id}/reject", headers=auth(actors["guide"])
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["data"]["guideId"] == ""
    assert rejected.json()["data"]["providerPickMode"] == "platform"

    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        assert row.status == states.ORDER_WAIT_PROVIDER
        assert row.guide_id == ""

    available = client.get(f"{BASE}/orders/available", headers=auth(actors["guide"])).json()["data"]
    assert any(item["id"] == order["id"] for item in available)


def test_expired_invitation_returns_order_to_pool(client: TestClient, actors: dict):
    order = direct_order(client, actors["owner"])
    with SessionLocal() as db:
        expired = matching.expire_invitations(db, utcnow() + timedelta(minutes=16))
        assert expired == 1
        row = db.get(Order, order["id"])
        assert row.guide_id == ""
        assert row.provider_pick_mode == "platform"


def test_direct_order_is_blocked_when_ttl_not_configured(client: TestClient, actors: dict, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "invite_ttl_minutes", None)
    response = client.post(
        f"{BASE}/orders",
        json={
            "patientId": "self",
            "packageId": "pkg_normal",
            "hospitalId": "hospital_pumch_bj",
            "department": "心内科",
            "visitAt": future_visit(),
            "guideId": "guide_001",
            "providerPickMode": "direct",
        },
        headers=auth(actors["owner"]),
    )
    assert response.status_code == 409
    assert "指定陪诊师" in response.json()["message"]

    cleared = client.post(
        f"{BASE}/orders",
        json={
            "patientId": "self",
            "packageId": "pkg_normal",
            "hospitalId": "hospital_pumch_bj",
            "department": "心内科",
            "visitAt": future_visit(),
            "providerPickMode": "platform",
        },
        headers=auth(actors["owner"]),
    )
    assert cleared.status_code == 200
