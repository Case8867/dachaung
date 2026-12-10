from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import beijing_string, digest_token, new_token, utcnow
from app.models import Session as UserSession
from app.models import User


@pytest.fixture
def actors() -> dict:
    with SessionLocal() as db:
        owner = User(id="usr_chat_owner", name="李女士", role="user")
        guide1 = User(id="usr_guide_001", name="周女士", role="guide", guide_id="guide_001")
        guide2 = User(id="usr_guide_002", name="陈先生", role="guide", guide_id="guide_002")
        outsider = User(id="usr_chat_outside", name="陌生人", role="user")
        db.add_all([owner, guide1, guide2, outsider])
        db.flush()
        tokens = {}
        for name, user in (
            ("owner", owner), ("guide1", guide1), ("guide2", guide2), ("outside", outsider)
        ):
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


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def create_order(client: TestClient, token: str, guide_id: str = "guide_001") -> str:
    payload = {
        "patientId": "self",
        "packageId": "pkg_normal",
        "hospitalId": "hospital_pumch_bj",
        "department": "心内科",
        "guideId": guide_id,
        "providerPickMode": "direct" if guide_id else "platform",
        "visitAt": beijing_string(utcnow() + timedelta(days=2)),
        "meeting": {"type": "outpatient_lobby", "detail": ""},
    }
    response = client.post("/api/v1/orders", json=payload, headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()["data"]["id"]


def test_chat_conversations_and_messages(client: TestClient, actors: dict):
    order_id = create_order(client, actors["owner"])

    owner_conversations = client.get("/api/v1/conversations", headers=auth(actors["owner"]))
    assert owner_conversations.status_code == 200, owner_conversations.text
    assert owner_conversations.json()["data"] == [
        {
            "id": order_id,
            "title": "周女士",
            "subtitle": "北京协和医院",
            "status": "WAIT_PROVIDER",
        }
    ]

    guide_conversations = client.get("/api/v1/conversations", headers=auth(actors["guide1"]))
    assert guide_conversations.json()["data"][0]["title"] == "李女士"

    sent = client.post(
        f"/api/v1/orders/{order_id}/chat",
        json={"content": "您好，在哪里见面？", "clientId": "msg-1"},
        headers=auth(actors["owner"]),
    )
    assert sent.status_code == 200, sent.text
    first_id = sent.json()["data"]["id"]
    assert sent.json()["data"]["mine"] is True

    guide_sent = client.post(
        f"/api/v1/orders/{order_id}/chat",
        json={"content": "门诊一层服务台", "clientId": "msg-2"},
        headers=auth(actors["guide1"]),
    )
    assert guide_sent.json()["data"]["mine"] is True

    messages = client.get(f"/api/v1/orders/{order_id}/chat", headers=auth(actors["owner"]))
    assert messages.status_code == 200, messages.text
    items = messages.json()["data"]
    assert [item["mine"] for item in items] == [True, False]
    assert [item["content"] for item in items] == ["您好，在哪里见面？", "门诊一层服务台"]

    duplicate = client.post(
        f"/api/v1/orders/{order_id}/chat",
        json={"content": "重复内容", "clientId": "msg-1"},
        headers=auth(actors["owner"]),
    )
    assert duplicate.json()["data"]["id"] == first_id
    assert duplicate.json()["data"]["content"] == "您好，在哪里见面？"

    blank = client.post(
        f"/api/v1/orders/{order_id}/chat",
        json={"content": "   ", "clientId": "msg-3"},
        headers=auth(actors["owner"]),
    )
    assert blank.status_code == 422

    outsider = client.get(f"/api/v1/orders/{order_id}/chat", headers=auth(actors["outside"]))
    assert outsider.status_code == 403

    other_guide = client.get(f"/api/v1/orders/{order_id}/chat", headers=auth(actors["guide2"]))
    assert other_guide.status_code == 403


def test_chat_state_limits(client: TestClient, actors: dict):
    public_order = create_order(client, actors["owner"], guide_id="")
    no_guide = client.get(f"/api/v1/orders/{public_order}/chat", headers=auth(actors["owner"]))
    assert no_guide.status_code == 409

    order_id = create_order(client, actors["owner"])
    client.post(f"/api/v1/orders/{order_id}/accept", headers=auth(actors["guide1"]))
    paid = client.post(f"/api/v1/orders/{order_id}/payments", headers=auth(actors["owner"]))
    payment = paid.json()["data"]
    client.post(
        "/api/v1/payments/callback/mock",
        json={
            "merchantTradeNo": payment["merchantTradeNo"],
            "tradeNo": "mocktrade-chat",
            "amountCents": payment["amountCents"],
            "status": "SUCCESS",
            "verified": True,
        },
    )
    for title in ("到达医院", "开始陪诊", "完成交接"):
        response = client.post(
            f"/api/v1/orders/{order_id}/events",
            json={"title": title},
            headers=auth(actors["guide1"]),
        )
        assert response.status_code == 200, response.text
    confirmed = client.post(
        f"/api/v1/orders/{order_id}/completion-confirm", headers=auth(actors["owner"])
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["data"]["status"] == "COMPLETED"
    closed = client.post(
        f"/api/v1/orders/{order_id}/chat",
        json={"content": "完成后还能发吗", "clientId": "msg-after"},
        headers=auth(actors["owner"]),
    )
    assert closed.status_code == 409
    readable = client.get(f"/api/v1/orders/{order_id}/chat", headers=auth(actors["owner"]))
    assert readable.status_code == 200


def test_chat_requires_login(client: TestClient):
    assert client.get("/api/v1/conversations").status_code == 401
