"""D-2：健康上下文接入会话与两条调用链（含双开关与默认 NOT_ENABLED）。"""

from datetime import date
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core import states
from app.core.database import SessionLocal
from app.core.security import digest_token, new_token, utcnow
from app.main import app
from app.models import AiConversation, AiMessage, FamilyAuthorization, MedicalRecord, PatientProfile, Session as UserSession, User
from app.models.business import Binding
from app.models.patient import AUTH_ACTIVE, PROFILE_ACTIVE
from app.services.llm import get_provider
from app.services.patients import ensure_self_profile
from tests.support import BASE, auth


class RecordingProvider:
    model = "gpt-ctx"

    def __init__(self):
        self.messages = None

    def complete(self, messages, *, timeout=None):
        self.messages = messages
        return "已根据记录回答"

    def stream(self, messages, *, timeout=None):
        self.messages = messages
        yield {"type": "delta", "content": "已"}


@pytest.fixture
def token():
    with SessionLocal() as db:
        user = User(id="usr_d2", name="本人", role="user")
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
    assert response.status_code == 200
    return response.json()["data"]["id"]


def _record(db, patient_id):
    db.add(
        MedicalRecord(
            id="r_d2", owner_id="usr_d2", patient_id=patient_id,
            title="患者张三病历", hospital="医院A", department="内科",
            record_type="outpatient", record_date=date(2026, 1, 2),
            verification_status=states.VERIFICATION_USER_CONFIRMED,
            storage_key="sk-file-secret", file_size=1, content_type="application/pdf",
        )
    )
    db.commit()


def test_context_switch_defaults_off_and_requires_ai_grant(client, token):
    cid = _conv(client, token)
    response = client.patch(f"{BASE}/ai/conversations/{cid}/context", json={"enabled": True}, headers=auth(token))
    assert response.status_code == 200  # 本人有 AI 权
    assert response.json()["data"]["contextEnabled"] is True

    off = client.patch(f"{BASE}/ai/conversations/{cid}/context", json={"enabled": False}, headers=auth(token))
    assert off.json()["data"]["contextEnabled"] is False


def test_family_without_ai_grant_cannot_enable_context(client, token):
    from tests.support import make_actors
    actors = make_actors([("fam", "usr_d2_fam", "user")])
    cid = _conv(client, token)
    response = client.patch(
        f"{BASE}/ai/conversations/{cid}/context", json={"enabled": True}, headers=auth(actors["fam"])
    )
    assert response.status_code in (403, 404)


def test_message_with_context_off_keeps_not_enabled(client, token):
    provider = RecordingProvider()
    app.dependency_overrides[get_provider] = lambda: provider
    try:
        cid = _conv(client, token)
        with SessionLocal() as db:
            conv = db.scalar(select(AiConversation).where(AiConversation.id == cid))
            _record(db, conv.patient_id)
        response = client.post(
            f"{BASE}/ai/conversations/{cid}/messages",
            json={"content": "你好", "useContext": True},
            headers=auth(token),
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["usedContext"] is False
    assert data["contextRefs"] == []
    assert data["contextReason"] == "NOT_ENABLED"
    assert all("已核验就诊记录元数据" not in m["content"] for m in provider.messages)


def test_message_with_context_on_injects_whitelist_and_audits(client, token):
    provider = RecordingProvider()
    app.dependency_overrides[get_provider] = lambda: provider
    try:
        cid = _conv(client, token)
        client.patch(f"{BASE}/ai/conversations/{cid}/context", json={"enabled": True}, headers=auth(token))
        with SessionLocal() as db:
            conv = db.scalar(select(AiConversation).where(AiConversation.id == cid))
            _record(db, conv.patient_id)
        response = client.post(
            f"{BASE}/ai/conversations/{cid}/messages",
            json={"content": "你好", "useContext": True, "clientMessageId": "ctx-on-1"},
            headers=auth(token),
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["usedContext"] is True
    assert data["contextReason"] == "OK"
    assert data["contextRefs"] == ["r_d2"]

    injected = [m["content"] for m in provider.messages if m["role"] == "system"]
    assert any("已核验就诊记录元数据" in c for c in injected)
    assert all("sk-file-secret" not in c and "张三的病历" not in c for c in injected)

    with SessionLocal() as db:
        assistant = db.scalar(
            select(AiMessage).where(
                AiMessage.conversation_id == cid, AiMessage.role == "assistant"
            )
        )
        assert assistant.used_context is True
        assert assistant.context_refs == ["r_d2"]
        from app.core.audit import AuditLog
        assert db.scalars(select(AuditLog)).all()


def test_stream_message_with_context_on_injects(client, token):
    provider = RecordingProvider()
    app.dependency_overrides[get_provider] = lambda: provider
    try:
        cid = _conv(client, token)
        client.patch(f"{BASE}/ai/conversations/{cid}/context", json={"enabled": True}, headers=auth(token))
        with SessionLocal() as db:
            conv = db.scalar(select(AiConversation).where(AiConversation.id == cid))
            _record(db, conv.patient_id)
        response = client.post(
            f"{BASE}/ai/conversations/{cid}/messages/stream",
            json={"content": "你好", "useContext": True, "clientMessageId": "ctx-stream-1"},
            headers=auth(token),
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    # 上下文只注入给模型，不回显给客户端
    assert any(
        "已核验就诊记录元数据" in m["content"]
        for m in provider.messages
        if m["role"] == "system"
    )
    assert "sk-file-secret" not in response.text
    assert "张三的病历" not in response.text
