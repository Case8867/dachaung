"""M7.2.8-A.1：并发幂等、锁互斥、锁异常释放、迁移索引异常。"""

import threading
import time
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.core.database import Base, SessionLocal
from app.core.locks import named_lock
from app.models import AiConversation, AiMessage, PatientProfile, User
from app.models.patient import PROFILE_ACTIVE
from app.services import ai_service
from tests.support import BASE, auth, make_actors


class CountingProvider:
    """线程安全的模型替身：计数 + 可选延迟，用于扩大并发窗口。"""

    model = "test-fake"

    def __init__(self, reply: str = "收到。", sleep: float = 0.0):
        self.reply_text = reply
        self.sleep = sleep
        self.calls = 0
        self._lock = threading.Lock()

    def complete(self, messages: list[dict], *, timeout: float | None = None) -> str:
        with self._lock:
            self.calls += 1
        if self.sleep:
            time.sleep(self.sleep)
        return self.reply_text


@pytest.fixture
def file_db(tmp_path):
    engine = create_engine(
        "sqlite:///" + str(tmp_path / "ai_concurr.db"),
        connect_args={"check_same_thread": False},
        poolclass=NullPool,
    )
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def sessions(file_db):
    return sessionmaker(bind=file_db, autoflush=False, autocommit=False, expire_on_commit=False)


def _seed(sessions, uid: str) -> str:
    with sessions() as db:
        user = User(id=uid, name=uid, role="user")
        db.add(user)
        db.flush()
        profile = PatientProfile(
            id="patient_" + uid,
            owner_user_id=uid,
            self_user_id=uid,
            display_name=uid,
            status=PROFILE_ACTIVE,
        )
        db.add(profile)
        conversation = AiConversation(
            id="conv_" + uid, user_id=uid, patient_id=profile.id, status="ACTIVE"
        )
        db.add(conversation)
        db.commit()
        return conversation.id


def _send(sessions, uid: str, conv_id: str, content: str, client_id: str, provider):
    with sessions() as db:
        viewer = db.get(User, uid)
        payload = SimpleNamespace(content=content, client_message_id=client_id, use_context=False)
        return ai_service.send_message(db, viewer, conv_id, payload, provider)


def _counts(sessions, conv_id: str):
    with sessions() as db:
        users = list(db.scalars(select(AiMessage).where(AiMessage.conversation_id == conv_id, AiMessage.role == "user")))
        assistants = list(db.scalars(select(AiMessage).where(AiMessage.conversation_id == conv_id, AiMessage.role == "assistant")))
        return users, assistants


# --------------------------------------------------------------------------
# 锁语义（SQLite 进程内锁）
# --------------------------------------------------------------------------


def test_named_lock_same_name_mutual_exclusion():
    entered = threading.Event()
    release = threading.Event()

    def holder():
        with named_lock("lk_same") as acq:
            assert acq is True
            entered.set()
            release.wait(2)

    thread = threading.Thread(target=holder)
    thread.start()
    assert entered.wait(2)
    with named_lock("lk_same", timeout_seconds=0.2) as acq:
        assert acq is False
    release.set()
    thread.join()


def test_named_lock_different_names_independent():
    entered = threading.Event()
    release = threading.Event()

    def holder():
        with named_lock("lk_A") as acq:
            assert acq is True
            entered.set()
            release.wait(2)

    thread = threading.Thread(target=holder)
    thread.start()
    assert entered.wait(2)
    started = time.monotonic()
    with named_lock("lk_B", timeout_seconds=1.0) as acq:
        assert acq is True
    assert time.monotonic() - started < 1.0
    release.set()
    thread.join()


def test_named_lock_released_on_exception():
    with pytest.raises(RuntimeError):
        with named_lock("lk_exc") as acq:
            assert acq is True
            raise RuntimeError("boom")
    with named_lock("lk_exc", timeout_seconds=0.2) as acq:
        assert acq is True


# --------------------------------------------------------------------------
# 并发幂等（真实线程 + 文件 SQLite）
# --------------------------------------------------------------------------


def test_concurrent_same_client_id_single_message_and_single_call(sessions):
    conv_id = _seed(sessions, "usr_conc_same")
    provider = CountingProvider(sleep=0.15)
    results = []

    def worker(i):
        try:
            data = _send(sessions, "usr_conc_same", conv_id, "你好" + str(i), "same-id", provider)
            results.append(("ok", data))
        except Exception as exc:  # noqa: BLE001
            results.append(("err", type(exc).__name__, str(exc)))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert all(r[0] == "ok" for r in results), results
    users, assistants = _counts(sessions, conv_id)
    assert len(users) == 1
    assert len(assistants) == 1
    assert provider.calls == 1


def test_concurrent_distinct_messages_not_corrupted(sessions):
    conv_id = _seed(sessions, "usr_conc_multi")
    provider = CountingProvider(sleep=0.1)
    results = []

    def worker(i):
        try:
            _send(sessions, "usr_conc_multi", conv_id, "问题" + str(i), "cid-" + str(i), provider)
            results.append("ok")
        except Exception as exc:  # noqa: BLE001
            results.append("err:" + str(exc))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert results == ["ok", "ok", "ok"], results
    users, assistants = _counts(sessions, conv_id)
    assert len(users) == 3
    assert len(assistants) == 3
    assert provider.calls == 3
    contents = {m.content for m in users}
    assert contents == {"问题0", "问题1", "问题2"}


# --------------------------------------------------------------------------
# 列表实时校验患者范围
# --------------------------------------------------------------------------


def test_list_drops_conversation_after_profile_inactive(client):
    # 通过真实 API 建会话后，把患者档案置为非 ACTIVE，列表不再返回该会话
    actors = make_actors([("a", "usr_list_scope_a", "user")])
    response = client.post(f"{BASE}/ai/conversations", json={"patientId": "self"}, headers=auth(actors["a"]))
    assert response.status_code == 200
    conv_id = response.json()["data"]["id"]

    with SessionLocal() as db:
        profile = db.scalar(select(PatientProfile).where(PatientProfile.self_user_id == "usr_list_scope_a"))
        profile.status = "INACTIVE"
        db.commit()

    listed = client.get(f"{BASE}/ai/conversations", headers=auth(actors["a"])).json()["data"]
    assert all(item["id"] != conv_id for item in listed)
