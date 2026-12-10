from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import beijing_string, digest_token, new_token, utcnow
from app.models import Session as UserSession
from app.models import User
from tests.support import BASE, accept, auth, create_order, pay


@pytest.fixture
def actors() -> dict:
    with SessionLocal() as db:
        owner = User(
            id="usr_meeting_owner",
            name="李女士",
            role="user",
            phone_verified=True,
            phone_number="+8613800138000",
            masked_phone="138****8000",
        )
        guide1 = User(
            id="usr_guide_001",
            name="周女士",
            role="guide",
            guide_id="guide_001",
            phone_verified=True,
            phone_number="+8613900139000",
            masked_phone="139****9000",
        )
        guide2 = User(
            id="usr_guide_002",
            name="陈先生",
            role="guide",
            guide_id="guide_002",
            phone_verified=True,
            phone_number="+8613700137000",
            masked_phone="137****7000",
        )
        db.add_all([owner, guide1, guide2])
        db.flush()
        tokens = {}
        for name, user in (("owner", owner), ("guide1", guide1), ("guide2", guide2)):
            token = new_token()
            db.add(
                UserSession(
                    token_digest=digest_token(token),
                    user_id=user.id,
                    expires_at=utcnow() + timedelta(hours=2),
                )
            )
            tokens[name] = token
        db.commit()
        return tokens


def paid_order(client: TestClient, tokens: dict) -> str:
    order = create_order(
        client,
        tokens["owner"],
        meeting={"type": "outpatient_lobby", "detail": "一层服务台"},
    )
    accept(client, tokens["guide1"], order["id"])
    pay(client, tokens["owner"], order["id"])
    return order["id"]


def test_meeting_update_confirm_and_contact(client: TestClient, actors: dict):
    order_id = paid_order(client, actors)

    stale = client.put(
        f"{BASE}/orders/{order_id}/meeting",
        json={"type": "custom", "detail": "门诊二楼电梯旁", "expectedRevision": 5},
        headers=auth(actors["owner"]),
    )
    assert stale.status_code == 409

    updated = client.put(
        f"{BASE}/orders/{order_id}/meeting",
        json={"type": "custom", "detail": "门诊二楼电梯旁", "expectedRevision": 1},
        headers=auth(actors["owner"]),
    )
    assert updated.status_code == 200, updated.text
    data = updated.json()["data"]
    assert data["meeting"]["revision"] == 2
    assert data["meeting"]["confirmedBy"] == ["user"]
    assert data["permissions"]["canConfirmMeeting"] is False

    unchanged = client.put(
        f"{BASE}/orders/{order_id}/meeting",
        json={"type": "custom", "detail": "门诊二楼电梯旁", "expectedRevision": 2},
        headers=auth(actors["owner"]),
    )
    assert unchanged.json()["data"]["meeting"]["revision"] == 2

    confirmed = client.post(
        f"{BASE}/orders/{order_id}/meeting/confirm",
        json={"expectedRevision": 2},
        headers=auth(actors["guide1"]),
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["data"]["meeting"]["confirmedBy"] == ["user", "guide"]

    repeated = client.post(
        f"{BASE}/orders/{order_id}/meeting/confirm",
        json={"expectedRevision": 2},
        headers=auth(actors["guide1"]),
    )
    assert repeated.status_code == 200
    assert len(repeated.json()["data"]["events"]) == len(confirmed.json()["data"]["events"])

    contact = client.get(f"{BASE}/orders/{order_id}/contact", headers=auth(actors["owner"]))
    assert contact.status_code == 200, contact.text
    assert contact.headers["Cache-Control"] == "no-store"
    assert contact.json()["data"] == {
        "role": "guide",
        "name": "周女士",
        "maskedPhone": "139****9000",
        "phoneNumber": "+8613900139000",
    }

    guide_contact = client.get(f"{BASE}/orders/{order_id}/contact", headers=auth(actors["guide1"]))
    assert guide_contact.json()["data"]["role"] == "user"
    assert guide_contact.json()["data"]["phoneNumber"] == "+8613800138000"

    outsider = client.get(f"{BASE}/orders/{order_id}/contact", headers=auth(actors["guide2"]))
    assert outsider.status_code == 403


def test_contact_state_limits(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"], meeting={"type": "main_entrance", "detail": ""})
    order_id = order["id"]

    pending = client.get(f"{BASE}/orders/{order_id}/contact", headers=auth(actors["owner"]))
    assert pending.status_code == 409

    accept(client, actors["guide1"], order_id)
    unpaid = client.get(f"{BASE}/orders/{order_id}/contact", headers=auth(actors["owner"]))
    assert unpaid.status_code == 409

    paid = pay(client, actors["owner"], order_id)
    assert paid["status"] == "WAIT_SERVICE"
    ready = client.get(f"{BASE}/orders/{order_id}/contact", headers=auth(actors["owner"]))
    assert ready.status_code == 200

    for title in ("到达医院", "开始陪诊", "完成交接"):
        response = client.post(
            f"{BASE}/orders/{order_id}/events",
            json={"title": title},
            headers=auth(actors["guide1"]),
        )
        assert response.status_code == 200, response.text

    finished = client.get(f"{BASE}/orders/{order_id}/contact", headers=auth(actors["owner"]))
    assert finished.status_code == 409
