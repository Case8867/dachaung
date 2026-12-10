import base64
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.security import digest_token, new_token, phone_lookup_key, utcnow
from app.models import Session as UserSession
from app.models import User


@pytest.fixture
def users() -> dict:
    settings = get_settings()
    with SessionLocal() as db:
        owner = User(
            id="usr_binding_a",
            name="李女士",
            role="user",
            phone_hmac=phone_lookup_key("+8613800138000", settings.phone_lookup_secret),
            phone_verified=True,
        )
        family = User(
            id="usr_binding_b",
            name="王女士",
            role="user",
            phone_hmac=phone_lookup_key("+8613900139000", settings.phone_lookup_secret),
            phone_verified=True,
        )
        guide = User(id="usr_binding_guide", name="周女士", role="guide", guide_id="guide_001")
        db.add_all([owner, family, guide])
        db.flush()
        tokens = {}
        for name, user in (("a", owner), ("b", family), ("guide", guide)):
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


def test_binding_full_flow(client: TestClient, users: dict):
    found = client.post(
        "/api/v1/bindings/lookup-phone",
        json={"phone": "13900139000"},
        headers=auth(users["a"]),
    )
    assert found.status_code == 200, found.text
    assert found.json()["data"] == {"id": "usr_binding_b", "name": "王女士"}

    denied = client.post(
        "/api/v1/bindings/lookup-phone",
        json={"phone": "13900139000"},
        headers=auth(users["guide"]),
    )
    assert denied.status_code == 403

    created = client.post(
        "/api/v1/bindings", json={"targetId": "usr_binding_b"}, headers=auth(users["a"])
    )
    assert created.status_code == 200, created.text
    binding_id = created.json()["data"]["id"]
    assert created.json()["data"]["state"] == "pending"

    duplicated = client.post(
        "/api/v1/bindings", json={"targetId": "usr_binding_b"}, headers=auth(users["a"])
    )
    assert duplicated.status_code == 409

    a_view = client.get("/api/v1/bindings", headers=auth(users["a"])).json()["data"]
    b_view = client.get("/api/v1/bindings", headers=auth(users["b"])).json()["data"]
    assert a_view["outgoing"][0]["state"] == "pending"
    assert b_view["incoming"][0]["direction"] == "incoming"

    rejected = client.post(
        f"/api/v1/bindings/{binding_id}/accept", headers=auth(users["b"])
    )
    assert rejected.status_code == 200
    assert rejected.json()["data"]["state"] == "active"

    patients_a = client.get("/api/v1/patients", headers=auth(users["a"])).json()["data"]
    patients_b = client.get("/api/v1/patients", headers=auth(users["b"])).json()["data"]
    # 本人档案 + 绑定目标档案；家属只有"代为预约"权限
    assert [item["id"] for item in patients_a] == [
        "patient_usr_binding_a",
        "patient_usr_binding_b",
    ]
    assert [item["isSelf"] for item in patients_a] == [True, False]
    assert patients_a[1]["name"] == "王女士"
    assert patients_a[1]["permissions"] == ["FAMILY_ORDER_CREATE"]
    assert [item["id"] for item in patients_b] == ["patient_usr_binding_b"]
    assert patients_b[0]["permissions"] and len(patients_b[0]["permissions"]) == 8


def test_binding_revoke_and_reject(client: TestClient, users: dict):
    created = client.post(
        "/api/v1/bindings", json={"targetId": "usr_binding_b"}, headers=auth(users["a"])
    ).json()["data"]
    binding_id = created["id"]

    revoke = client.post(f"/api/v1/bindings/{binding_id}/revoke", headers=auth(users["a"]))
    assert revoke.status_code == 200
    assert revoke.json()["data"]["state"] == "revoked"

    again = client.post(
        "/api/v1/bindings", json={"targetId": "usr_binding_b"}, headers=auth(users["a"])
    )
    assert again.status_code == 200
    assert again.json()["data"]["id"] == binding_id

    reject = client.post(f"/api/v1/bindings/{binding_id}/reject", headers=auth(users["b"]))
    assert reject.json()["data"]["state"] == "rejected"
    assert [item["id"] for item in client.get("/api/v1/patients", headers=auth(users["a"])).json()["data"]] == [
        "patient_usr_binding_a"
    ]


def test_binding_revoke_revokes_order_permission(client: TestClient, users: dict):
    created = client.post(
        "/api/v1/bindings", json={"targetId": "usr_binding_b"}, headers=auth(users["a"])
    ).json()["data"]
    binding_id = created["id"]
    client.post(f"/api/v1/bindings/{binding_id}/accept", headers=auth(users["b"]))

    before = client.get("/api/v1/patients", headers=auth(users["a"])).json()["data"]
    assert [item["id"] for item in before] == [
        "patient_usr_binding_a",
        "patient_usr_binding_b",
    ]

    client.post(f"/api/v1/bindings/{binding_id}/revoke", headers=auth(users["a"]))
    after = client.get("/api/v1/patients", headers=auth(users["a"])).json()["data"]
    assert [item["id"] for item in after] == ["patient_usr_binding_a"]


def test_invite_flow(client: TestClient, users: dict):
    invite = client.post("/api/v1/bindings/invites", headers=auth(users["a"]))
    assert invite.status_code == 200, invite.text
    data = invite.json()["data"]
    assert 16 <= len(data["token"]) <= 32
    assert base64.b64decode(data["qrBase64"]).startswith(b"\x89PNG")

    redeemed = client.post(
        "/api/v1/bindings/invites/redeem",
        json={"token": data["token"]},
        headers=auth(users["b"]),
    )
    assert redeemed.status_code == 200
    assert redeemed.json()["data"] == {"id": "usr_binding_a", "name": "李女士"}

    reused = client.post(
        "/api/v1/bindings/invites/redeem",
        json={"token": data["token"]},
        headers=auth(users["b"]),
    )
    assert reused.status_code == 410

    self_redeem = client.post("/api/v1/bindings/invites", headers=auth(users["b"])).json()["data"]
    invalid = client.post(
        "/api/v1/bindings/invites/redeem",
        json={"token": self_redeem["token"]},
        headers=auth(users["b"]),
    )
    assert invalid.status_code == 410


def test_binding_requires_login(client: TestClient):
    assert client.get("/api/v1/bindings").status_code == 401
    assert client.get("/api/v1/patients").status_code == 401
