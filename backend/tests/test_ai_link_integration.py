"""C-3：两条业务链路错误语义一致、Mock 来源标识与密钥不外泄。"""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import digest_token, new_token, utcnow
from app.main import app
from app.models import Session as UserSession
from app.models import User
from app.services.llm import (
    AiCallError,
    AiRuntimeConfig,
    AUTHENTICATION_FAILED,
    NOT_CONFIGURED,
    OpenAiCompatProvider,
    RATE_LIMITED,
    get_provider,
)
from app.services.patients import ensure_self_profile
from tests.support import BASE, auth


class FailingProvider:
    model = "test-failing"

    def __init__(self, code: str):
        self.code = code

    def complete(self, messages, *, timeout=None):
        raise AiCallError(self.code)

    def stream(self, messages, *, timeout=None):
        raise NotImplementedError


class MockishProvider:
    model = "mock"

    def complete(self, messages, *, timeout=None):
        return "[mock|provider_mode=mock] 模拟回复"

    def stream(self, messages, *, timeout=None):
        raise NotImplementedError


@pytest.fixture
def token():
    with SessionLocal() as db:
        user = User(id="usr_c3_link", name="用户", role="user")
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


def _conv(client, token):
    response = client.post(f"{BASE}/ai/conversations", json={"patientId": "self"}, headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()["data"]["id"]


@pytest.mark.parametrize("code", [NOT_CONFIGURED, AUTHENTICATION_FAILED, RATE_LIMITED])
def test_both_routes_share_error_mapping(client, token, code):
    statuses = []
    for route in ("agent", "session"):
        app.dependency_overrides[get_provider] = lambda c=code: FailingProvider(c)
        try:
            if route == "agent":
                response = client.post(
                    f"{BASE}/agent/reply",
                    json={"messages": [{"role": "user", "content": "你好"}]},
                    headers=auth(token),
                )
            else:
                response = client.post(
                    f"{BASE}/ai/conversations/{_conv(client, token)}/messages",
                    json={"content": "你好"},
                    headers=auth(token),
                )
        finally:
            app.dependency_overrides.clear()
        statuses.append(response.status_code)
    assert statuses[0] == statuses[1]


def test_session_records_structured_error_class(client, token):
    conv_id = _conv(client, token)
    app.dependency_overrides[get_provider] = lambda: FailingProvider(RATE_LIMITED)
    try:
        response = client.post(
            f"{BASE}/ai/conversations/{conv_id}/messages",
            json={"content": "你好", "clientMessageId": "err-1"},
            headers=auth(token),
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 429

    messages = client.get(f"{BASE}/ai/conversations/{conv_id}/messages", headers=auth(token)).json()["data"]
    failed = [m for m in messages if m["role"] == "assistant" and m["status"] == "FAILED"]
    assert len(failed) == 1
    assert failed[0]["errorClass"] == RATE_LIMITED


def test_mock_source_not_disguised(client, token):
    app.dependency_overrides[get_provider] = lambda: MockishProvider()
    try:
        session = client.post(
            f"{BASE}/ai/conversations/{_conv(client, token)}/messages",
            json={"content": "你好"},
            headers=auth(token),
        )
        legacy = client.post(
            f"{BASE}/agent/reply",
            json={"messages": [{"role": "user", "content": "你好"}]},
            headers=auth(token),
        )
    finally:
        app.dependency_overrides.clear()
    assert "mock" in session.json()["data"]["assistantMessage"]["content"]
    assert session.json()["data"]["model"] == "mock"
    assert "mock" in legacy.json()["data"]["reply"]


def test_api_key_not_in_logs(caplog):
    cfg = AiRuntimeConfig(
        mode="openai",
        base_url="https://api.example.com/v1",
        model="gpt-test",
        api_key="sk-very-secret-value",
        timeout=2.0,
        max_retries=0,
    )
    provider = OpenAiCompatProvider(cfg)
    with caplog.at_level("ERROR"):
        with pytest.raises(AiCallError):
            provider.complete([{"role": "user", "content": "敏感健康文本"}])
    assert "sk-very-secret-value" not in caplog.text
    assert "敏感健康文本" not in caplog.text
