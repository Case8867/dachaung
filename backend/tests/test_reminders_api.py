from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import digest_token, new_token, utcnow
from app.models import Session as UserSession
from app.models import User


@pytest.fixture
def tokens() -> dict:
    with SessionLocal() as db:
        owner = User(id="usr_reminder_owner", name="李女士", role="user")
        other = User(id="usr_reminder_other", name="王女士", role="user")
        guide = User(id="usr_guide_001", name="周女士", role="guide", guide_id="guide_001")
        db.add_all([owner, other, guide])
        db.flush()
        result = {}
        for name, user in (("owner", owner), ("other", other), ("guide", guide)):
            token = new_token()
            db.add(
                UserSession(
                    token_digest=digest_token(token),
                    user_id=user.id,
                    expires_at=utcnow() + timedelta(hours=2),
                )
            )
            result[name] = token
        db.commit()
        return result


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_reminder_create_toggle_and_isolation(client: TestClient, tokens: dict):
    payload = {
        "title": "复诊前准备",
        "content": "带好身份证、医保卡与既往检查报告",
        "remindAt": "2026-12-01 07:00",
    }
    created = client.post("/api/v1/reminders", json=payload, headers=auth(tokens["owner"]))
    assert created.status_code == 200, created.text
    item = created.json()["data"]
    assert item["done"] is False
    assert item["remindAt"] == "2026-12-01 07:00"

    first = client.post(
        f"/api/v1/reminders/{item['id']}/complete", headers=auth(tokens["owner"])
    )
    assert first.json()["data"]["done"] is True
    second = client.post(
        f"/api/v1/reminders/{item['id']}/complete", headers=auth(tokens["owner"])
    )
    assert second.json()["data"]["done"] is False

    other = client.post(
        f"/api/v1/reminders/{item['id']}/complete", headers=auth(tokens["other"])
    )
    assert other.status_code == 404

    guide = client.get("/api/v1/reminders", headers=auth(tokens["guide"]))
    assert guide.status_code == 403

    listed = client.get("/api/v1/reminders", headers=auth(tokens["owner"]))
    assert len(listed.json()["data"]) == 1


def test_reminder_invalid_date(client: TestClient, tokens: dict):
    invalid = client.post(
        "/api/v1/reminders",
        json={
            "title": "复查提醒",
            "content": "按时复查",
            "remindAt": "2026-02-30 25:70",
        },
        headers=auth(tokens["owner"]),
    )
    assert invalid.status_code == 422


def test_reminders_require_login(client: TestClient):
    assert client.get("/api/v1/reminders").status_code == 401
