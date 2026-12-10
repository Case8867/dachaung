"""M7.2.8-A：AI 会话持久化、多轮上下文、幂等、隔离与异常处理。"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.database import SessionLocal
from app.main import app
from app.models import AiMessage, PatientProfile, User
from app.services.llm import get_provider
from app.services.patients import ensure_self_profile
from tests.support import BASE, auth, make_actors

# 用稳定中文内容，便于断言
M1 = "第一次就诊需要准备哪些资料？"
M2 = "陪诊能帮我做什么？"


class FakeAiProvider:
    model = "test-fake"

    def __init__(self, reply: str = "可以先确认就诊城市和时间。", error: Exception | None = None):
        self.reply_text = reply
        self.error = error
        self.calls: list[list[dict]] = []

    def complete(self, messages: list[dict], *, timeout: float | None = None) -> str:
        self.calls.append(list(messages))
        if self.error:
            raise self.error
        return self.reply_text


@pytest.fixture
def fake() -> FakeAiProvider:
    provider = FakeAiProvider()
    app.dependency_overrides[get_provider] = lambda: provider
    yield provider
    app.dependency_overrides.clear()


def create_conv(client: TestClient, token: str, patient_id: str = "self") -> dict:
    response = client.post(f"{BASE}/ai/conversations", json={"patientId": patient_id}, headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_create_list_get(client: TestClient):
    actors = make_actors([("a", "usr_ai_list_a", "user")])
    conv = create_conv(client, actors["a"])
    assert conv["patientId"].startswith("patient_")
    assert conv["status"] == "ACTIVE"
    assert conv["contextEnabled"] is False

    listed = client.get(f"{BASE}/ai/conversations", headers=auth(actors["a"])).json()["data"]
    assert any(item["id"] == conv["id"] for item in listed)

    got = client.get(f"{BASE}/ai/conversations/{conv['id']}", headers=auth(actors["a"])).json()["data"]
    assert got["id"] == conv["id"]


def test_multi_turn_context_served_from_db(client: TestClient, fake: FakeAiProvider):
    actors = make_actors([("a", "usr_ai_turn_a", "user")])
    conv = create_conv(client, actors["a"])

    for i, text in enumerate([M1, M2, "到院后找谁报到？"]):
        response = client.post(
            f"{BASE}/ai/conversations/{conv['id']}/messages",
            json={"content": text, "clientMessageId": f"c{i}"},
            headers=auth(actors["a"]),
        )
        assert response.status_code == 200, response.text
        data = response.json()["data"]
        assert data["assistantMessage"]["content"]
        assert data["usedContext"] is False
        assert data["contextReason"] == "NOT_ENABLED"

    # 第 3 次调用的上游应包含第 1、2 轮的 user/assistant 内容（服务端构建的上下文）
    third_call = fake.calls[-1]
    contents = " ".join(m["content"] for m in third_call)
    assert M1 in contents and M2 in contents
    assert third_call[0]["role"] == "system"


def test_cross_account_isolation(client: TestClient):
    actors = make_actors([("a", "usr_ai_x_a", "user"), ("b", "usr_ai_x_b", "user")])
    conv = create_conv(client, actors["a"])
    response = client.get(f"{BASE}/ai/conversations/{conv['id']}", headers=auth(actors["b"]))
    assert response.status_code == 404
    response = client.post(
        f"{BASE}/ai/conversations/{conv['id']}/messages",
        json={"content": "越权"},
        headers=auth(actors["b"]),
    )
    assert response.status_code == 404


def test_family_and_stranger_denied(client: TestClient):
    actors = make_actors([("owner", "usr_ai_fam_o", "user"), ("other", "usr_ai_fam_x", "user")])
    # other 的本人档案 id
    with SessionLocal() as db:
        profile = db.scalar(select(PatientProfile).where(PatientProfile.self_user_id == "usr_ai_fam_x"))
        # 尚未建档：调用 self 触发建档后取 id
        if profile is None:
            other_user = db.get(User, "usr_ai_fam_x")
            profile = ensure_self_profile(db, other_user)
        other_patient_id = profile.id

    response = client.post(
        f"{BASE}/ai/conversations",
        json={"patientId": other_patient_id},
        headers=auth(actors["owner"]),
    )
    assert response.status_code == 403


def test_duplicate_client_message_id_idempotent(client: TestClient, fake: FakeAiProvider):
    actors = make_actors([("a", "usr_ai_dup_a", "user")])
    conv = create_conv(client, actors["a"])
    body = {"content": M1, "clientMessageId": "dup-1"}
    first = client.post(f"{BASE}/ai/conversations/{conv['id']}/messages", json=body, headers=auth(actors["a"]))
    assert first.status_code == 200
    calls_before = len(fake.calls)

    second = client.post(f"{BASE}/ai/conversations/{conv['id']}/messages", json=body, headers=auth(actors["a"]))
    assert second.status_code == 200
    data = second.json()["data"]
    assert data["replayed"] is True
    assert data["userMessage"]["id"] == first.json()["data"]["userMessage"]["id"]
    assert len(fake.calls) == calls_before  # 未再次调用模型


def test_unconfigured_provider_persists_failed(client: TestClient):
    actors = make_actors([("a", "usr_ai_noconf_a", "user")])
    conv = create_conv(client, actors["a"])
    # 未覆盖 provider → 走 DisabledAiProvider（未配置 → 503）
    response = client.post(
        f"{BASE}/ai/conversations/{conv['id']}/messages",
        json={"content": "你好"},
        headers=auth(actors["a"]),
    )
    assert response.status_code == 503

    with SessionLocal() as db:
        msgs = db.query(AiMessage).filter(AiMessage.conversation_id == conv["id"]).all()
        roles = [m.role for m in msgs]
        assert roles.count("user") == 1
        assistant = [m for m in msgs if m.role == "assistant"]
        assert len(assistant) == 1
        assert assistant[0].status == "FAILED"
        assert assistant[0].content == ""
        assert assistant[0].error_class == "NOT_CONFIGURED"


def test_upstream_error_persists_failed(client: TestClient, fake: FakeAiProvider):
    fake.error = RuntimeError("AI 上游返回 500")
    actors = make_actors([("a", "usr_ai_err_a", "user")])
    conv = create_conv(client, actors["a"])
    response = client.post(
        f"{BASE}/ai/conversations/{conv['id']}/messages",
        json={"content": "你好"},
        headers=auth(actors["a"]),
    )
    assert response.status_code == 502
    with SessionLocal() as db:
        assistant = db.query(AiMessage).filter(AiMessage.conversation_id == conv["id"], AiMessage.role == "assistant").first()
        assert assistant.status == "FAILED"
        assert assistant.error_class == "UPSTREAM_ERROR"


def test_empty_reply_is_failure(client: TestClient, fake: FakeAiProvider):
    fake.reply_text = "   "
    actors = make_actors([("a", "usr_ai_empty_a", "user")])
    conv = create_conv(client, actors["a"])
    response = client.post(
        f"{BASE}/ai/conversations/{conv['id']}/messages",
        json={"content": "你好"},
        headers=auth(actors["a"]),
    )
    assert response.status_code == 502


def test_archive_and_delete(client: TestClient, fake: FakeAiProvider):
    actors = make_actors([("a", "usr_ai_arch_a", "user")])
    conv = create_conv(client, actors["a"])
    client.post(f"{BASE}/ai/conversations/{conv['id']}/messages", json={"content": "你好"}, headers=auth(actors["a"]))

    archived = client.post(f"{BASE}/ai/conversations/{conv['id']}/archive", headers=auth(actors["a"]))
    assert archived.json()["data"]["status"] == "ARCHIVED"

    # 归档后发送 → 409
    response = client.post(
        f"{BASE}/ai/conversations/{conv['id']}/messages",
        json={"content": "还能发吗"},
        headers=auth(actors["a"]),
    )
    assert response.status_code == 409

    # ACTIVE 列表不再包含，ARCHIVED 列表包含
    active = client.get(f"{BASE}/ai/conversations?status=ACTIVE", headers=auth(actors["a"])).json()["data"]
    archived_list = client.get(f"{BASE}/ai/conversations?status=ARCHIVED", headers=auth(actors["a"])).json()["data"]
    assert all(item["id"] != conv["id"] for item in active)
    assert any(item["id"] == conv["id"] for item in archived_list)

    deleted = client.delete(f"{BASE}/ai/conversations/{conv['id']}", headers=auth(actors["a"]))
    assert deleted.json()["data"]["status"] == "DELETED"
    assert client.get(f"{BASE}/ai/conversations/{conv['id']}", headers=auth(actors["a"])).status_code == 404


def test_use_context_ignored_in_phase_a(client: TestClient, fake: FakeAiProvider):
    actors = make_actors([("a", "usr_ai_ctx_a", "user")])
    conv = create_conv(client, actors["a"])
    response = client.post(
        f"{BASE}/ai/conversations/{conv['id']}/messages",
        json={"content": "结合我的健康档案看看", "clientMessageId": "ctx-1", "useContext": True},
        headers=auth(actors["a"]),
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["usedContext"] is False
    assert data["contextReason"] == "NOT_ENABLED"
    assert data["contextRefs"] == []


def test_messages_pagination_and_roles(client: TestClient, fake: FakeAiProvider):
    actors = make_actors([("a", "usr_ai_pg_a", "user")])
    conv = create_conv(client, actors["a"])
    for i, text in enumerate([M1, M2]):
        client.post(
            f"{BASE}/ai/conversations/{conv['id']}/messages",
            json={"content": text, "clientMessageId": f"pg{i}"},
            headers=auth(actors["a"]),
        )
    msgs = client.get(f"{BASE}/ai/conversations/{conv['id']}/messages", headers=auth(actors["a"])).json()["data"]
    roles = [m["role"] for m in msgs]
    assert roles == ["user", "assistant", "user", "assistant"]
