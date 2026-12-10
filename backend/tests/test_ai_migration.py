"""M7.2.8-A.1：v0015 迁移幂等、索引存在性与索引异常上抛。"""

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.pool import StaticPool

from app.core.migrations import ensure_registry
from app.migrations import v0015_ai_conversations as v15


def _engine():
    return create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)


def test_v0015_idempotent_and_indexes_present():
    engine = _engine()
    with engine.begin() as conn:
        ensure_registry(conn)
        add_ai_conversations = v15.add_ai_conversations
        add_ai_conversations(conn)
    with engine.begin() as conn:
        # 重复执行应幂等，不抛异常
        add_ai_conversations(conn)

    insp = inspect(engine)
    assert insp.has_table("ai_conversations")
    assert insp.has_table("ai_messages")

    conv_idx = {i["name"] for i in insp.get_indexes("ai_conversations")}
    assert {"ix_conv_user_status", "ix_conv_patient"} <= conv_idx

    msg_idx = {i["name"] for i in insp.get_indexes("ai_messages")}
    assert "ix_ai_msg_conv" in msg_idx

    unique = [tuple(u["column_names"]) for u in insp.get_unique_constraints("ai_messages")]
    assert ("conversation_id", "client_message_id") in unique


def test_index_creation_skipped_when_exists(monkeypatch):
    executed = []

    class FakeConn:
        def execute(self, sql):
            executed.append(sql)

    monkeypatch.setattr(v15, "has_index", lambda conn, table, name: True)
    v15._create_index(FakeConn(), "ai_conversations", "ix_x", "CREATE INDEX ix_x ON t(c)")
    assert executed == []


def test_index_creation_raises_on_unexpected_error(monkeypatch):
    class Boom(Exception):
        pass

    class FakeConn:
        def execute(self, sql):
            raise Boom("index broken")

    monkeypatch.setattr(v15, "has_index", lambda conn, table, name: False)
    with pytest.raises(Boom):
        v15._create_index(FakeConn(), "ai_conversations", "ix_x", "CREATE INDEX ix_x ON t(c)")
