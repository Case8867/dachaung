from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import digest_token, new_id, new_token, utcnow
from app.models import Order, Review, Session as UserSession
from app.models import User


@pytest.fixture
def tokens() -> dict:
    with SessionLocal() as db:
        guide = User(id="usr_guide_001", name="周女士", role="guide", guide_id="guide_001")
        pending = User(
            id="usr_guide_pending", name="待审核", role="guide", guide_id="guide_pending_001"
        )
        user = User(id="usr_guide_visitor", name="李女士", role="user")
        db.add_all([guide, pending, user])
        db.flush()
        result = {}
        for name, item in (("guide", guide), ("pending", pending), ("user", user)):
            token = new_token()
            db.add(
                UserSession(
                    token_digest=digest_token(token),
                    user_id=item.id,
                    expires_at=utcnow() + timedelta(hours=2),
                )
            )
            result[name] = token
        db.commit()
        return result


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_guide_private_views(client: TestClient, tokens: dict):
    profile = client.get("/api/v1/guide/profile", headers=auth(tokens["guide"]))
    assert profile.status_code == 200, profile.text
    assert profile.json()["data"]["name"] == "周女士"
    assert profile.json()["data"]["reviewStatus"] == "approved"

    income = client.get("/api/v1/guide/income", headers=auth(tokens["guide"]))
    assert income.json()["data"] == {
        "total": 0,
        "gross": 0,
        "commission": 0,
        "pending": 0,
        "settled": 0,
        "items": [],
    }

    with SessionLocal() as db:
        for rating in (5, 3):
            order = Order(
                id=new_id("order"),
                owner_id="usr_guide_visitor",
                patient_id="usr_guide_visitor",
                guide_id="guide_001",
                hospital_id="hospital_pumch_bj",
                visit_at=utcnow() + timedelta(days=1),
                budget_min=100,
                budget_max=200,
                status="COMPLETED",
            )
            db.add(order)
            db.flush()
            db.add(
                Review(
                    id=new_id("review"),
                    order_id=order.id,
                    rating=rating,
                    content="准时到达",
                    created_at=utcnow(),
                )
            )
        db.commit()

    reviews = client.get("/api/v1/guide/reviews", headers=auth(tokens["guide"]))
    assert reviews.status_code == 200, reviews.text
    data = reviews.json()["data"]
    assert data["rating"] == 4.0
    assert data["count"] == 2
    assert all("id" in item and "createdAt" in item for item in data["items"])


def test_guide_permissions(client: TestClient, tokens: dict):
    assert client.get("/api/v1/guide/profile", headers=auth(tokens["user"])).status_code == 403
    assert client.get("/api/v1/guide/profile", headers=auth(tokens["pending"])).status_code == 403
    assert client.get("/api/v1/guide/reviews", headers=auth(tokens["pending"])).status_code == 403


def test_json_record_endpoint_rejects_empty_payload(client: TestClient, tokens: dict):
    # 前端 api.createRecord 建档入口已开放，空字段由请求校验拦截
    assert client.post("/api/v1/records", json={}, headers=auth(tokens["user"])).status_code == 422
