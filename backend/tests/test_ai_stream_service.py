"""C-4：服务端 SSE 事件、断连 INTERRUPTED、错误落库与幂等/权限回归。"""

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.security import digest_token, new_token, utcnow
from app.main import app
from app.models import AiMessage, Session as UserSession, User
from app.services.llm import AUTHENTICATION_FAILED, AiCallError, get_provider
from app.services.patients import ensure_self_profile
from tests.support import BASE, auth


class StreamProvider:
    model = "gpt-stream"

    def __init__(self, chunks=("你", "好"), error=None):
        self.chunks = chunks
        self.error = error
        self.calls = 0

    def complete(self, messages, *, timeout=None):
        return "".join(self.chunks)

    def stream(self, messages, *, timeout=None):
        self.calls += 1
        if self.error:
            raise self.error
        for chunk in self.chunks:
            yield {"type": "delta", "content": chunk}


@pytest.fixture
def token():
    with SessionLocal() as db:
        user = User(id="usr_c4", name="用户", role="user")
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


def parse_sse(text):
    events = []
    for block in text.strip().split("\n\n"):
        if not block.strip():
            continue
        lines = block.splitlines()
        event_type = next((l[7:] for l in lines if l.startswith("event: ")), "")
        data = next((l[6:] for l in lines if l.startswith("data: ")), "{}")
        events.append((event_type, json.loads(data)))
    return events


def assistant_message(cid):
    with SessionLocal() as db:
        return db.scalar(
            select(AiMessage).where(
                AiMessage.conversation_id == cid, AiMessage.role == "assistant"
            )
        )


def test_stream_event_sequence_and_db(client, token):
    provider = StreamProvider(("你", "好"))
    app.dependency_overrides[get_provider] = lambda: provider
    try:
        cid = conv_id(client, token)
        response = client.post(
            f"{BASE}/ai/conversations/{cid}/messages/stream",
            json={"content": "你好", "clientMessageId": "sse-1"},
            headers=auth(token),
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)
    types = [t for t, _ in events]
    assert types[0] == "meta"
    assert types[1] == "start"
    assert types[-1] == "done"
    assert [d["content"] for t, d in events if t == "delta"] == ["你", "好"]
    assert events[0][1]["model"] == "gpt-stream"

    msg = assistant_message(cid)
    assert msg.status == "COMPLETED"
    assert msg.content == "你好"
    assert msg.model == "gpt-stream"


def test_stream_error_event_and_failed_db(client, token):
    provider = StreamProvider(error=AiCallError(AUTHENTICATION_FAILED))
    app.dependency_overrides[get_provider] = lambda: provider
    try:
        cid = conv_id(client, token)
        response = client.post(
            f"{BASE}/ai/conversations/{cid}/messages/stream",
            json={"content": "你好", "clientMessageId": "sse-err"},
            headers=auth(token),
        )
    finally:
        app.dependency_overrides.clear()

    events = parse_sse(response.text)
    assert any(t == "error" for t, _ in events)
    error = next(d for t, d in events if t == "error")
    assert error["errorClass"] == AUTHENTICATION_FAILED

    msg = assistant_message(cid)
    assert msg.status == "FAILED"
    assert msg.error_class == AUTHENTICATION_FAILED
    assert msg.content == ""


def test_stream_idempotent_second_request_no_model_call(client, token):
    provider = StreamProvider()
    app.dependency_overrides[get_provider] = lambda: provider
    try:
        cid = conv_id(client, token)
        body = {"content": "你好", "clientMessageId": "sse-idem"}
        first = client.post(f"{BASE}/ai/conversations/{cid}/messages/stream", json=body, headers=auth(token))
        second = client.post(f"{BASE}/ai/conversations/{cid}/messages/stream", json=body, headers=auth(token))
    finally:
        app.dependency_overrides.clear()

    assert first.status_code == second.status_code == 200
    second_events = parse_sse(second.text)
    assert second_events[0][1]["replayed"] is True
    assert provider.calls == 1

    with SessionLocal() as db:
        users = db.scalars(
            select(AiMessage).where(
                AiMessage.conversation_id == cid, AiMessage.role == "user"
            )
        ).all()
        assert len(users) == 1


def test_stream_generator_disconnect_marks_interrupted(client, token):
    from types import SimpleNamespace

    from app.core.database import SessionLocal as SL
    from app.models import AiConversation
    from app.services import ai_service

    provider = StreamProvider(("第一", "第二", "第三"))
    cid = conv_id(client, token)
    with SL() as db:
        user = db.get(User, "usr_c4")
        assert user is not None
        conv = db.get(AiConversation, cid)
        payload = SimpleNamespace(content="断连测试", client_message_id="sse-disc", use_context=False)
        gen = ai_service.stream_message_events(db, user, conv.id, payload, provider)
        next(gen)  # meta
        next(gen)  # start
        next(gen)  # 第一
        next(gen)  # 第二
        gen.close()  # 模拟客户端断连

    with SL() as db:
        msg = db.scalar(
            select(AiMessage).where(
                AiMessage.conversation_id == conv.id, AiMessage.role == "assistant"
            )
        )
        assert msg.status == "INTERRUPTED"
        assert msg.content == "第一第二"
        assert "第三" not in msg.content


def test_stream_unauthorized_use_context_rejected_before_model(client, token):
    actors = __import__("tests.support", fromlist=["make_actors"]).make_actors(
        [("fam", "usr_c4_fam", "user")]
    )
    app.dependency_overrides[get_provider] = lambda: StreamProvider()
    try:
        cid = conv_id(client, token)
        response = client.post(
            f"{BASE}/ai/conversations/{cid}/messages/stream",
            json={"content": "你好", "useContext": True},
            headers=auth(actors["fam"]),
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code in (403, 404)


def test_stream_concurrent_distinct_messages_keep_pairing(tmp_path):
    """真实线程并发同一会话不同消息（文件 SQLite 隔离）：无半截 COMPLETED。"""
    import threading
    from types import SimpleNamespace

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import NullPool

    from app.core.database import Base
    from app.models import AiConversation, AiMessage, PatientProfile, User
    from app.services import ai_service as svc
    from app.models.patient import PROFILE_ACTIVE

    engine = create_engine(
        "sqlite:///" + str(tmp_path / "stream_conc.db"),
        connect_args={"check_same_thread": False},
        poolclass=NullPool,
    )
    Base.metadata.create_all(engine)
    Sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with Sessions() as db:
        user = User(id="usr_stream_conc", name="用户", role="user")
        db.add(user)
        db.flush()
        db.add(PatientProfile(id="patient_stream_conc", owner_user_id=user.id, self_user_id=user.id, display_name="本人", status=PROFILE_ACTIVE))
        conv = AiConversation(id="conv_stream_conc", user_id=user.id, patient_id="patient_stream_conc", status="ACTIVE")
        db.add(conv)
        db.commit()

    provider = StreamProvider(("A", "B"))
    errors = []

    def worker(i):
        try:
            with Sessions() as db:
                viewer = db.get(User, "usr_stream_conc")
                conversation = db.get(AiConversation, "conv_stream_conc")
                payload = SimpleNamespace(content=f"问题{i}", client_message_id=f"sse-c{i}", use_context=False)
                events = list(svc.stream_message_events(db, viewer, conversation.id, payload, provider))
                if not any(e["type"] == "done" for e in events):
                    errors.append(f"missing done for {i}")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{i}: {type(exc).__name__}: {exc}")

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    engine.dispose()

    assert errors == [], errors
    check_engine = create_engine("sqlite:///" + str(tmp_path / "stream_conc.db"))
    with sessionmaker(bind=check_engine)() as db:
        users = db.scalars(select(AiMessage).where(AiMessage.conversation_id == "conv_stream_conc", AiMessage.role == "user")).all()
        assistants = db.scalars(select(AiMessage).where(AiMessage.conversation_id == "conv_stream_conc", AiMessage.role == "assistant")).all()
    assert len(users) == len(assistants) == 3
    assert {m.client_message_id for m in users} == {"sse-c0", "sse-c1", "sse-c2"}
    for msg in assistants:
        assert msg.status == "COMPLETED"
        assert msg.content == "AB"
