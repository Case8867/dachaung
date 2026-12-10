"""C-3.1 P1-2：失败消息记录本次尝试的模型标识。"""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.security import digest_token, new_token, utcnow
from app.main import app
from app.models import AiMessage, Session as UserSession, User
from app.services.llm import (
    AiCallError,
    AUTHENTICATION_FAILED,
    NOT_CONFIGURED,
    OpenAiCompatProvider,
    get_provider,
)
from app.services.patients import ensure_self_profile
from tests.support import BASE, auth


@pytest.fixture
def token():
    with SessionLocal() as db:
        user = User(id="usr_c31", name="用户", role="user")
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


def failed_message(cid):
    with SessionLocal() as db:
        return db.scalar(
            select(AiMessage).where(
                AiMessage.conversation_id == cid, AiMessage.role == "assistant"
            )
        )


def test_openai_failure_records_configured_model(client, token, monkeypatch):
    monkeypatch.setattr(
        "app.services.llm.get_settings",
        lambda: __import__("app.core.config", fromlist=["Settings"]).Settings(
            ai_provider_mode="openai",
            ai_base_url="https://api.invalid/v1",
            ai_model="gpt-real-config",
            ai_api_key="sk-secret-should-not-leak",
            ai_max_retries=0,
            ai_timeout=0.5,
        ),
    )
    cid = conv_id(client, token)
    response = client.post(
        f"{BASE}/ai/conversations/{cid}/messages",
        json={"content": "你好"},
        headers=auth(token),
    )
    assert response.status_code in (502, 504)

    failed = failed_message(cid)
    assert failed.status == "FAILED"
    assert failed.model == "gpt-real-config"
    assert failed.error_class in {
        "UPSTREAM_ERROR", "UPSTREAM_TIMEOUT", "AUTHENTICATION_FAILED", "RATE_LIMITED"
    }
    assert "sk-secret-should-not-leak" not in (failed.content or "")
    assert "你好" not in (failed.content or "")


def test_mock_failure_records_mock_model(client, token):
    class FailingMock:
        model = "mock"

        def complete(self, messages, *, timeout=None):
            raise AiCallError(AUTHENTICATION_FAILED)

        def stream(self, messages, *, timeout=None):
            raise NotImplementedError

    app.dependency_overrides[get_provider] = lambda: FailingMock()
    try:
        cid = conv_id(client, token)
        response = client.post(
            f"{BASE}/ai/conversations/{cid}/messages",
            json={"content": "敏感用户正文"},
            headers=auth(token),
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 502

    failed = failed_message(cid)
    assert failed.status == "FAILED"
    assert failed.model == "mock"
    assert failed.error_class == AUTHENTICATION_FAILED


def test_not_configured_failure_allows_empty_model(client, token):
    class NoModelProvider:
        model = ""

        def complete(self, messages, *, timeout=None):
            raise AiCallError(NOT_CONFIGURED)

        def stream(self, messages, *, timeout=None):
            raise NotImplementedError

    app.dependency_overrides[get_provider] = lambda: NoModelProvider()
    try:
        cid = conv_id(client, token)
        response = client.post(
            f"{BASE}/ai/conversations/{cid}/messages",
            json={"content": "你好"},
            headers=auth(token),
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 503

    failed = failed_message(cid)
    assert failed.status == "FAILED"
    assert failed.model == ""
    assert failed.error_class == NOT_CONFIGURED


def test_error_record_does_not_leak_sensitive_data(client, token):
    class LeakyErrorProvider:
        model = "Bearer sk-leak-secret https://internal.example/v1 用户敏感正文"

        def complete(self, messages, *, timeout=None):
            raise AiCallError(AUTHENTICATION_FAILED, detail="用户敏感正文 sk-leak-secret")

        def stream(self, messages, *, timeout=None):
            raise NotImplementedError

    app.dependency_overrides[get_provider] = lambda: LeakyErrorProvider()
    try:
        cid = conv_id(client, token)
        response = client.post(
            f"{BASE}/ai/conversations/{cid}/messages",
            json={"content": "用户敏感正文"},
            headers=auth(token),
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 502

    failed = failed_message(cid)
    assert failed.status == "FAILED"
    assert failed.model == ""  # 清洗后拒绝写入
    assert "sk-leak-secret" not in (failed.content or "")
    assert "用户敏感正文" not in (failed.content or "")
