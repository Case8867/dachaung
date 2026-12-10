"""M7.2.8-B：AI 健康上下文授权与边界测试。"""

import secrets
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.access import ai_profile_access
from app.core.database import SessionLocal
from app.core.security import utcnow
from app.main import app
from app.models import Binding, FamilyAuthorization, PatientProfile, User
from app.services.llm import get_provider
from app.services.patients import ensure_self_profile
from tests.support import BASE, auth, issue_token, make_actors


class FakeAiProvider:
    model = "test-fake"

    def __init__(self, reply: str = "收到。"):
        self.reply_text = reply
        self.calls: list[list[dict]] = []

    def complete(self, messages: list[dict], *, timeout: float | None = None) -> str:
        self.calls.append(list(messages))
        return self.reply_text


@pytest.fixture
def fake() -> FakeAiProvider:
    provider = FakeAiProvider()
    app.dependency_overrides[get_provider] = lambda: provider
    yield provider
    app.dependency_overrides.clear()


def ensure_profile(uid: str) -> str:
    with SessionLocal() as db:
        user = db.get(User, uid)
        return ensure_self_profile(db, user).id


def set_binding(requester: str, target: str) -> str:
    with SessionLocal() as db:
        binding = Binding(
            id="bd_" + secrets.token_hex(9),
            requester_id=requester,
            target_id=target,
            state="active",
        )
        db.add(binding)
        db.commit()
        return binding.id


def grant(client, owner_token: str, profile_id: str, grantee_uid: str, code: str, expires_at=None):
    body = {"granteeUserId": grantee_uid, "permissionCode": code}
    if expires_at is not None:
        body["expiresAt"] = expires_at
    response = client.post(
        f"{BASE}/patients/{profile_id}/authorizations",
        json=body,
        headers=auth(owner_token),
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def create_conv(client, token: str, patient_id: str):
    response = client.post(f"{BASE}/ai/conversations", json={"patientId": patient_id}, headers=auth(token))
    return response


def send_context(client, token: str, conv_id: str, content: str = "结合健康档案看看"):
    return client.post(
        f"{BASE}/ai/conversations/{conv_id}/messages",
        json={"content": content, "useContext": True},
        headers=auth(token),
    )


# --------------------------------------------------------------------------
# B-01 本人
# --------------------------------------------------------------------------


def test_self_use_context_returns_not_enabled(client, fake):
    actors = make_actors([("o", "usr_ba_self", "user")])
    pid = ensure_profile("usr_ba_self")
    conv = create_conv(client, actors["o"], pid)
    assert conv.status_code == 200, conv.text
    response = send_context(client, actors["o"], conv.json()["data"]["id"])
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["usedContext"] is False
    assert data["contextReason"] == "NOT_ENABLED"


# --------------------------------------------------------------------------
# B-02 HEALTH_VIEW 不能替代 AI 授权
# --------------------------------------------------------------------------


def test_health_view_does_not_grant_ai_access(client):
    actors = make_actors([("o", "usr_ba_o", "user"), ("f", "usr_ba_f", "user")])
    pid = ensure_profile("usr_ba_o")
    set_binding("usr_ba_f", "usr_ba_o")
    grant(client, actors["o"], pid, "usr_ba_f", "FAMILY_HEALTH_VIEW")

    response = create_conv(client, actors["f"], pid)
    assert response.status_code == 403

    with SessionLocal() as db:
        family = db.get(User, "usr_ba_f")
        assert ai_profile_access(db, family, pid) is False


# --------------------------------------------------------------------------
# B-03 家属授权后
# --------------------------------------------------------------------------


def test_family_with_ai_grant_can_request_context(client, fake):
    actors = make_actors([("o", "usr_ba_o2", "user"), ("f", "usr_ba_f2", "user")])
    pid = ensure_profile("usr_ba_o2")
    set_binding("usr_ba_f2", "usr_ba_o2")
    grant(client, actors["o"], pid, "usr_ba_f2", "FAMILY_AI_PROFILE_READ")

    conv = create_conv(client, actors["f"], pid)
    assert conv.status_code == 200, conv.text
    response = send_context(client, actors["f"], conv.json()["data"]["id"])
    assert response.status_code == 200, response.text
    assert response.json()["data"]["usedContext"] is False
    assert response.json()["data"]["contextReason"] == "NOT_ENABLED"


# --------------------------------------------------------------------------
# B-04 撤销后 403
# --------------------------------------------------------------------------


def test_revoke_ai_grant_blocks_context(client, fake):
    actors = make_actors([("o", "usr_ba_o3", "user"), ("f", "usr_ba_f3", "user")])
    pid = ensure_profile("usr_ba_o3")
    set_binding("usr_ba_f3", "usr_ba_o3")
    authorization = grant(client, actors["o"], pid, "usr_ba_f3", "FAMILY_AI_PROFILE_READ")

    conv = create_conv(client, actors["f"], pid)
    assert conv.status_code == 200, conv.text

    revoked = client.delete(
        f"{BASE}/patients/{pid}/authorizations/{authorization['id']}",
        headers=auth(actors["o"]),
    )
    assert revoked.status_code == 200

    response = send_context(client, actors["f"], conv.json()["data"]["id"])
    assert response.status_code == 403


# --------------------------------------------------------------------------
# B-05 解绑后 403
# --------------------------------------------------------------------------


def test_unbind_blocks_ai_context(client, fake):
    actors = make_actors([("o", "usr_ba_o4", "user"), ("f", "usr_ba_f4", "user")])
    pid = ensure_profile("usr_ba_o4")
    binding_id = set_binding("usr_ba_f4", "usr_ba_o4")
    grant(client, actors["o"], pid, "usr_ba_f4", "FAMILY_AI_PROFILE_READ")

    conv = create_conv(client, actors["f"], pid)
    assert conv.status_code == 200, conv.text

    unbind = client.post(f"{BASE}/bindings/{binding_id}/revoke", headers=auth(actors["o"]))
    assert unbind.status_code == 200

    response = send_context(client, actors["f"], conv.json()["data"]["id"])
    assert response.status_code == 403


# --------------------------------------------------------------------------
# B-06 过期授权 403
# --------------------------------------------------------------------------


def test_expired_ai_grant_denied(client):
    actors = make_actors([("o", "usr_ba_o5", "user"), ("f", "usr_ba_f5", "user")])
    pid = ensure_profile("usr_ba_o5")
    set_binding("usr_ba_f5", "usr_ba_o5")
    grant(client, actors["o"], pid, "usr_ba_f5", "FAMILY_AI_PROFILE_READ", expires_at="2000-01-01")

    response = create_conv(client, actors["f"], pid)
    assert response.status_code == 403

    with SessionLocal() as db:
        family = db.get(User, "usr_ba_f5")
        assert ai_profile_access(db, family, pid) is False


# --------------------------------------------------------------------------
# B-07 代建 owner 不自动放行
# --------------------------------------------------------------------------


def test_daijian_owner_cannot_read_ai_context(client, fake):
    actors = make_actors([("o", "usr_ba_o6", "user")])
    # 代建档：owner_user_id == viewer，self_user_id is None
    created = client.post(
        f"{BASE}/patients",
        json={"displayName": "父亲", "relationToOwner": "father"},
        headers=auth(actors["o"]),
    )
    assert created.status_code == 200, created.text
    profile_id = created.json()["data"]["id"]

    conv = create_conv(client, actors["o"], profile_id)
    assert conv.status_code == 200, conv.text  # L1 允许代建 owner 绑定会话

    response = send_context(client, actors["o"], conv.json()["data"]["id"])
    assert response.status_code == 403  # L2 不凭 owner 自动放行

    with SessionLocal() as db:
        owner = db.get(User, "usr_ba_o6")
        assert ai_profile_access(db, owner, profile_id) is False


# --------------------------------------------------------------------------
# B-08 陪诊师 / 管理员不自动获得
# --------------------------------------------------------------------------


def test_guide_and_admin_cannot_read_ai_context(client):
    actors = make_actors([("o", "usr_ba_o7", "user"), ("g", "usr_ba_guide", "guide", "guide_001")])
    pid = ensure_profile("usr_ba_o7")

    guide_conv = create_conv(client, actors["g"], pid)
    assert guide_conv.status_code == 403

    with SessionLocal() as db:
        admin = User(id="usr_ba_admin", name="管理员", role="user", staff_role="admin")
        db.add(admin)
        db.flush()
        admin_token = issue_token(db, admin)
        db.commit()

    admin_conv = create_conv(client, admin_token, pid)
    assert admin_conv.status_code == 403


# --------------------------------------------------------------------------
# B-09 越权隔离
# --------------------------------------------------------------------------


def test_family_cannot_bind_patient_without_grant(client):
    actors = make_actors([("o", "usr_ba_o8", "user"), ("o2", "usr_ba_o8b", "user"), ("f", "usr_ba_f8", "user")])
    pid = ensure_profile("usr_ba_o8")
    pid2 = ensure_profile("usr_ba_o8b")
    set_binding("usr_ba_f8", "usr_ba_o8")
    grant(client, actors["o"], pid, "usr_ba_f8", "FAMILY_AI_PROFILE_READ")

    # 有 A 授权，但无权绑定 B
    response = create_conv(client, actors["f"], pid2)
    assert response.status_code == 403


# --------------------------------------------------------------------------
# B-10 ai_profile_access 单元
# --------------------------------------------------------------------------


def test_ai_profile_access_matrix(client):
    actors = make_actors(
        [("self", "usr_ba_self2", "user"), ("fam", "usr_ba_fam2", "user"), ("stranger", "usr_ba_str", "user")]
    )
    pid = ensure_profile("usr_ba_self2")
    set_binding("usr_ba_fam2", "usr_ba_self2")
    grant(client, actors["self"], pid, "usr_ba_fam2", "FAMILY_AI_PROFILE_READ")

    with SessionLocal() as db:
        owner = db.get(User, "usr_ba_self2")
        family = db.get(User, "usr_ba_fam2")
        stranger = db.get(User, "usr_ba_str")

        assert ai_profile_access(db, owner, pid) is True          # 本人
        assert ai_profile_access(db, family, pid) is True         # 授权+绑定
        assert ai_profile_access(db, stranger, pid) is False      # 无关系

        # 撤销绑定 → 立即失效
        binding = db.scalar(select(Binding).where(Binding.requester_id == "usr_ba_fam2"))
        binding.state = "revoked"
        db.flush()
        assert ai_profile_access(db, family, pid) is False


# --------------------------------------------------------------------------
# B-11 授权自然过期后，旧会话立即 403
# --------------------------------------------------------------------------


def test_expired_ai_grant_blocks_existing_conversation(client, fake):
    actors = make_actors([("o", "usr_ba_o9", "user"), ("f", "usr_ba_f9", "user")])
    pid = ensure_profile("usr_ba_o9")
    set_binding("usr_ba_f9", "usr_ba_o9")
    grant(client, actors["o"], pid, "usr_ba_f9", "FAMILY_AI_PROFILE_READ")

    conv = create_conv(client, actors["f"], pid)
    assert conv.status_code == 200, conv.text  # 授权有效时已建立会话

    # 授权自然过期：把 expires_at 拨到过去（等价于授权到期）
    with SessionLocal() as db:
        row = db.scalar(
            select(FamilyAuthorization).where(
                FamilyAuthorization.patient_id == pid,
                FamilyAuthorization.grantee_user_id == "usr_ba_f9",
                FamilyAuthorization.permission_code == "FAMILY_AI_PROFILE_READ",
            )
        )
        row.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()

    # 旧会话继续发送 → 实时校验立即 403，不调用模型
    response = send_context(client, actors["f"], conv.json()["data"]["id"])
    assert response.status_code == 403
    assert fake.calls == []


# --------------------------------------------------------------------------
# B-12 未授权请求不触发模型调用
# --------------------------------------------------------------------------


def test_unauthorized_context_does_not_call_model(client, fake):
    actors = make_actors([("o", "usr_ba_o10", "user")])
    # 代建档案：L1 允许绑定会话，L2 无 AI 授权 → 403，且不调模型
    created = client.post(
        f"{BASE}/patients",
        json={"displayName": "父亲", "relationToOwner": "father"},
        headers=auth(actors["o"]),
    )
    assert created.status_code == 200, created.text
    profile_id = created.json()["data"]["id"]

    conv = create_conv(client, actors["o"], profile_id)
    assert conv.status_code == 200, conv.text

    response = send_context(client, actors["o"], conv.json()["data"]["id"])
    assert response.status_code == 403
    assert fake.calls == []
