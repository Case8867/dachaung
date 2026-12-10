"""C-5：模型信息与 error_class 持久化（复用 A 阶段字段，无新增迁移）。"""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import digest_token, new_token, utcnow
from app.main import app
from app.models import AiMessage, Session as UserSession, User
from app.services.llm import AUTHENTICATION_FAILED, AiCallError, get_provider
from app.services.patients import ensure_self_profile
from tests.support import BASE, auth


class Provider:
    def __init__(self, model: str, fail_code: str | None = None):
        self.model = model
        self.fail_code = fail_code

    def complete(self, messages, *, timeout=None):
        if self.fail_code:
            raise AiCallError(self.fail_code)
        return "回复"

    def stream(self, messages, *, timeout=None):
        raise NotImplementedError


@pytest.fixture
def token():
    with SessionLocal() as db:
        user = User(id="usr_c5", name="用户", role="user")
        db.add(user)
        db.flush()
        ensure_self_profile(db, user)
        value = new_token()
        db.add(
            UserSession(
                token_digest=digest_token(value),
                user_id=user.id,
                expires_at=utcnow() + timedelta(hours=2),
            )
        )
        db.commit()
        return value


def conv_id(client, token):
    return client.post(f"{BASE}/ai/conversations", json={"patientId": "self"}, headers=auth(token)).json()["data"]["id"]


def test_success_records_actual_model(client, token):
    cid = conv_id(client, token)
    app.dependency_overrides[get_provider] = lambda: Provider("gpt-real-name")
    try:
        response = client.post(
            f"{BASE}/ai/conversations/{cid}/messages",
            json={"content": "你好", "clientMessageId": "ok-1"},
            headers=auth(token),
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["data"]["model"] == "gpt-real-name"

    with SessionLocal() as db:
        assistant = db.scalar(
            __import__("sqlalchemy").select(AiMessage).where(
                AiMessage.conversation_id == cid, AiMessage.role == "assistant"
            )
        )
        assert assistant.model == "gpt-real-name"
        assert assistant.status == "COMPLETED"
        assert assistant.error_class == ""


def test_failure_records_error_class(client, token):
    cid = conv_id(client, token)
    app.dependency_overrides[get_provider] = lambda: Provider("gpt-real-name", AUTHENTICATION_FAILED)
    try:
        response = client.post(
            f"{BASE}/ai/conversations/{cid}/messages",
            json={"content": "你好", "clientMessageId": "fail-1"},
            headers=auth(token),
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 502

    with SessionLocal() as db:
        failed = db.scalar(
            __import__("sqlalchemy").select(AiMessage).where(
                AiMessage.conversation_id == cid, AiMessage.role == "assistant"
            )
        )
        assert failed.status == "FAILED"
        assert failed.error_class == AUTHENTICATION_FAILED
        assert failed.content == ""


def test_mock_source_not_disguised_as_real(client, token):
    cid = conv_id(client, token)
    app.dependency_overrides[get_provider] = lambda: Provider("mock")
    try:
        response = client.post(
            f"{BASE}/ai/conversations/{cid}/messages",
            json={"content": "你好", "clientMessageId": "mock-1"},
            headers=auth(token),
        )
    finally:
        app.dependency_overrides.clear()
    assert response.json()["data"]["model"] == "mock"


def test_no_api_key_in_response(client, token):
    cid = conv_id(client, token)
    app.dependency_overrides[get_provider] = lambda: Provider("gpt-test")
    try:
        response = client.post(
            f"{BASE}/ai/conversations/{cid}/messages",
            json={"content": "你好"},
            headers=auth(token),
        )
    finally:
        app.dependency_overrides.clear()
    body = response.text
    assert "sk-" not in body
    assert "api_key" not in body
