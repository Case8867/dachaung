from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core import permissions
from app.core.database import SessionLocal
from app.core.security import beijing_string, digest_token, new_token, utcnow
from app.models import Session as UserSession
from app.models import User


def _token(db, user: User) -> str:
    value = new_token()
    db.add(
        UserSession(
            token_digest=digest_token(value),
            user_id=user.id,
            expires_at=utcnow() + timedelta(hours=2),
        )
    )
    return value


@pytest.fixture
def actors() -> dict:
    with SessionLocal() as db:
        owner = User(id="usr_pat_owner", name="李女士", role="user")
        family = User(id="usr_pat_family", name="王女士", role="user")
        stranger = User(id="usr_pat_stranger", name="陌生人", role="user")
        db.add_all([owner, family, stranger])
        db.flush()
        tokens = {name: _token(db, user) for name, user in (
            ("owner", owner), ("family", family), ("stranger", stranger)
        )}
        db.commit()
        return tokens


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def visit_at(days: int = 3) -> str:
    return beijing_string(utcnow() + timedelta(days=days))


def order_payload(patient_id: str) -> dict:
    return {
        "patientId": patient_id,
        "packageId": "pkg_normal",
        "hospitalId": "hospital_pumch_bj",
        "department": "心内科",
        "visitAt": visit_at(),
    }


def test_self_profile_is_created_and_lists_all_permissions(client: TestClient, actors: dict):
    data = client.get("/api/v1/patients", headers=auth(actors["owner"])).json()["data"]
    assert len(data) == 1
    profile = data[0]
    assert profile["id"] == "patient_usr_pat_owner"
    assert profile["isSelf"] is True
    assert profile["relation"] == "self"
    assert set(profile["permissions"]) == set(permissions.PERMISSION_CODES)

    again = client.get("/api/v1/patients", headers=auth(actors["owner"])).json()["data"]
    assert [item["id"] for item in again] == [profile["id"]]


def test_create_profile_and_order_on_behalf(client: TestClient, actors: dict):
    created = client.post(
        "/api/v1/patients",
        json={"displayName": "张阿姨", "relationToOwner": "母亲", "gender": "女"},
        headers=auth(actors["owner"]),
    )
    assert created.status_code == 200, created.text
    profile = created.json()["data"]
    assert profile["isSelf"] is False
    assert profile["relation"] == "母亲"

    order = client.post(
        "/api/v1/orders", json=order_payload(profile["id"]), headers=auth(actors["owner"])
    )
    assert order.status_code == 200, order.text
    assert order.json()["data"]["patientId"] == profile["id"]
    assert order.json()["data"]["patientName"] == "张阿姨"

    self_order = client.post(
        "/api/v1/orders", json=order_payload("self"), headers=auth(actors["owner"])
    )
    assert self_order.json()["data"]["patientName"] == "本人"


def test_authorization_grants_and_revokes_order_permission(client: TestClient, actors: dict):
    owner_profile = client.get("/api/v1/patients", headers=auth(actors["owner"])).json()["data"][0]
    target = "patient_usr_pat_family"

    # 未授权时不能替对方预约
    denied = client.post(
        "/api/v1/orders", json=order_payload(target), headers=auth(actors["stranger"])
    )
    assert denied.status_code == 403

    granted = client.post(
        f"/api/v1/patients/{owner_profile['id']}/authorizations",
        json={
            "granteeUserId": "usr_pat_stranger",
            "permissionCode": permissions.ORDER_CREATE,
        },
        headers=auth(actors["owner"]),
    )
    assert granted.status_code == 200, granted.text
    authorization = granted.json()["data"]
    assert authorization["permissionCode"] == "FAMILY_ORDER_CREATE"
    assert authorization["permissionLabel"] == "代为预约"

    allowed = client.post(
        "/api/v1/orders",
        json=order_payload(owner_profile["id"]),
        headers=auth(actors["stranger"]),
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"]["patientName"] == "李女士"

    listed = client.get(
        f"/api/v1/patients/{owner_profile['id']}/authorizations",
        headers=auth(actors["owner"]),
    ).json()["data"]
    assert [row["permissionCode"] for row in listed] == ["FAMILY_ORDER_CREATE"]

    revoked = client.delete(
        f"/api/v1/patients/{owner_profile['id']}/authorizations/{authorization['id']}",
        headers=auth(actors["owner"]),
    )
    assert revoked.status_code == 200

    after = client.post(
        "/api/v1/orders",
        json=order_payload(owner_profile["id"]),
        headers=auth(actors["stranger"]),
    )
    assert after.status_code == 403


def test_health_view_does_not_allow_booking(client: TestClient, actors: dict):
    owner_profile = client.get("/api/v1/patients", headers=auth(actors["owner"])).json()["data"][0]
    granted = client.post(
        f"/api/v1/patients/{owner_profile['id']}/authorizations",
        json={
            "granteeUserId": "usr_pat_family",
            "permissionCode": permissions.HEALTH_VIEW,
        },
        headers=auth(actors["owner"]),
    )
    assert granted.status_code == 200

    denied = client.post(
        "/api/v1/orders",
        json=order_payload(owner_profile["id"]),
        headers=auth(actors["family"]),
    )
    assert denied.status_code == 403

    shared = client.get("/api/v1/patients", headers=auth(actors["family"])).json()["data"]
    assert [item["id"] for item in shared] == ["patient_usr_pat_family", owner_profile["id"]]
    assert shared[1]["permissions"] == [permissions.HEALTH_VIEW]


def test_profile_access_is_denied_for_strangers(client: TestClient, actors: dict):
    owner_profile = client.get("/api/v1/patients", headers=auth(actors["owner"])).json()["data"][0]
    denied = client.get(
        f"/api/v1/patients/{owner_profile['id']}", headers=auth(actors["stranger"])
    )
    assert denied.status_code == 403

    grants = client.get(
        f"/api/v1/patients/{owner_profile['id']}/authorizations",
        headers=auth(actors["stranger"]),
    )
    assert grants.status_code == 403


def test_unknown_patient_reference_is_rejected(client: TestClient, actors: dict):
    response = client.post(
        "/api/v1/orders", json=order_payload("usr_pat_family"), headers=auth(actors["owner"])
    )
    assert response.status_code in (403, 404)


def test_patients_require_login(client: TestClient):
    assert client.get("/api/v1/patients").status_code == 401
    assert client.post("/api/v1/patients", json={"displayName": "x"}).status_code == 401
