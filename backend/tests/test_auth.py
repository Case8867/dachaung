from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.models import User

PHONE = "13800138000"


def send_code(client: TestClient, purpose: str, phone: str = PHONE, role: str = "user"):
    response = client.post(
        "/api/v1/auth/sms-code", json={"phone": phone, "role": role, "purpose": purpose}
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]["requestId"]


def register(client: TestClient, code: str, request_id: str, role: str = "user", phone: str = PHONE):
    return client.post(
        "/api/v1/auth/register",
        json={
            "phone": phone,
            "role": role,
            "code": code,
            "requestId": request_id,
            "password": "example-pass-123",
        },
    )


def login_password(client: TestClient, role: str = "user", password: str = "example-pass-123"):
    return client.post(
        "/api/v1/auth/login",
        json={"phone": PHONE, "role": role, "method": "password", "password": password},
    )


def test_health_and_protected_route(client: TestClient):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "ok", "data": {"status": "ok"}}
    assert response.headers.get("X-Request-ID")

    denied = client.post("/api/v1/account/phone", json={"code": "dummy"})
    assert denied.status_code == 401
    assert denied.json()["code"] == 401


def test_register_then_password_login(client: TestClient, sms):
    request_id = send_code(client, "register")
    registered = register(client, sms.last_code, request_id)
    assert registered.status_code == 200, registered.text
    data = registered.json()["data"]
    assert data["registered"] is True
    assert data["reviewStatus"] == ""

    logged = login_password(client)
    assert logged.status_code == 200, logged.text
    session = logged.json()["data"]
    assert session["role"] == "user"
    assert session["user"]["maskedPhone"] == "138****8000"
    assert session["user"]["phoneVerified"] is True

    with_token = client.post(
        "/api/v1/account/phone", json={"code": "dummy"}, headers={"Authorization": f"Bearer {session['token']}"}
    )
    assert with_token.status_code in (200, 502, 503)


def test_sms_login_and_wrong_password(client: TestClient, sms):
    request_id = send_code(client, "register")
    assert register(client, sms.last_code, request_id).status_code == 200

    wrong = login_password(client, password="wrong-password-1")
    assert wrong.status_code == 401
    assert wrong.json()["code"] == 401

    login_request = send_code(client, "login")
    logged = client.post(
        "/api/v1/auth/login",
        json={
            "phone": PHONE,
            "role": "user",
            "method": "sms",
            "code": sms.last_code,
            "requestId": login_request,
        },
    )
    assert logged.status_code == 200, logged.text
    assert logged.json()["data"]["token"]


def test_challenge_purpose_and_reuse(client: TestClient, sms):
    request_id = send_code(client, "register")
    assert register(client, sms.last_code, request_id).status_code == 200

    login_id = send_code(client, "login")
    wrong_purpose = register(client, sms.last_code, login_id)
    assert wrong_purpose.status_code == 422

    logged = client.post(
        "/api/v1/auth/login",
        json={
            "phone": PHONE,
            "role": "user",
            "method": "sms",
            "code": sms.last_code,
            "requestId": login_id,
        },
    )
    assert logged.status_code == 200
    reused = client.post(
        "/api/v1/auth/login",
        json={
            "phone": PHONE,
            "role": "user",
            "method": "sms",
            "code": sms.last_code,
            "requestId": login_id,
        },
    )
    assert reused.status_code == 422


def test_reset_password_revokes_all_sessions(client: TestClient, sms):
    request_id = send_code(client, "register")
    assert register(client, sms.last_code, request_id).status_code == 200
    first = login_password(client).json()["data"]["token"]
    second = login_password(client).json()["data"]["token"]

    reset_request = send_code(client, "reset")
    reset = client.post(
        "/api/v1/auth/password/reset",
        json={
            "phone": PHONE,
            "role": "user",
            "code": sms.last_code,
            "requestId": reset_request,
            "password": "new-example-pass-456",
        },
    )
    assert reset.status_code == 200, reset.text

    for token in (first, second):
        check = client.post(
            "/api/v1/account/phone", json={"code": "dummy"}, headers={"Authorization": f"Bearer {token}"}
        )
        assert check.status_code == 401

    assert login_password(client).status_code == 401
    assert login_password(client, password="new-example-pass-456").status_code == 200


def test_guide_pending_and_approval(client: TestClient, sms):
    request_id = send_code(client, "register", role="guide")
    created = register(client, sms.last_code, request_id, role="guide")
    assert created.json()["data"]["reviewStatus"] == "pending"
    assert login_password(client, role="guide").status_code == 403

    with SessionLocal() as db:
        user = db.query(User).filter(User.role == "guide").first()
        user.review_status = "approved"
        db.commit()

    logged = login_password(client, role="guide")
    assert logged.status_code == 200
    assert logged.json()["data"]["role"] == "guide"


def test_duplicate_phone_and_role_mismatch(client: TestClient, sms):
    request_id = send_code(client, "register")
    assert register(client, sms.last_code, request_id).status_code == 200

    other_id = send_code(client, "register", role="guide")
    duplicated = register(client, sms.last_code, other_id, role="guide")
    assert duplicated.status_code == 409

    assert login_password(client, role="guide").status_code == 403
    assert login_password(client, password="short").status_code == 401


def test_rate_limits_and_validation(client: TestClient, sms):
    send_code(client, "register")
    repeated = client.post(
        "/api/v1/auth/sms-code",
        json={"phone": PHONE, "role": "user", "purpose": "register"},
    )
    assert repeated.status_code == 429

    invalid = client.post(
        "/api/v1/auth/sms-code",
        json={"phone": "12345", "role": "user", "purpose": "register"},
    )
    assert invalid.status_code == 422

    weak = client.post(
        "/api/v1/auth/register",
        json={
            "phone": PHONE,
            "role": "user",
            "code": "123456",
            "requestId": "anything",
            "password": "abc",
        },
    )
    assert weak.status_code == 422

    mixed = client.post(
        "/api/v1/auth/login",
        json={
            "phone": PHONE,
            "role": "user",
            "method": "password",
            "password": "example-pass-123",
            "code": "123456",
        },
    )
    assert mixed.status_code == 422


def test_logout_revokes_current_session(client: TestClient, sms):
    request_id = send_code(client, "register")
    assert register(client, sms.last_code, request_id).status_code == 200
    token = login_password(client).json()["data"]["token"]
    headers = {"Authorization": f"Bearer {token}"}

    logged_out = client.post("/api/v1/auth/logout", headers=headers)
    assert logged_out.status_code == 200
    assert logged_out.json()["data"]["ok"] is True

    check = client.post("/api/v1/account/phone", json={"code": "dummy"}, headers=headers)
    assert check.status_code == 401
