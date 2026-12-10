"""M7.2.8-A：AI 会话与消息表。

纯新增：不改任何历史表，不删除任何历史数据。
布尔列沿用 `BOOLEAN NOT NULL DEFAULT 0`（与 v0004/v0012 一致，SQLite/MySQL 通用）。
不建物理外键（与 business.py:181 的逻辑外键风格一致）。
"""

from sqlalchemy import text

from app.core.migrations import has_index, has_table, migration

CREATE_CONVERSATIONS = (
    "CREATE TABLE IF NOT EXISTS ai_conversations ("
    " id VARCHAR(48) PRIMARY KEY,"
    " user_id VARCHAR(48) NOT NULL,"
    " patient_id VARCHAR(48) NOT NULL DEFAULT '',"
    " title VARCHAR(80) NOT NULL DEFAULT '',"
    " status VARCHAR(16) NOT NULL DEFAULT 'ACTIVE',"
    " context_enabled BOOLEAN NOT NULL DEFAULT 0,"
    " context_code VARCHAR(40) NOT NULL DEFAULT '',"
    " last_message_at DATETIME NULL,"
    " archived_at DATETIME NULL,"
    " created_at DATETIME NOT NULL,"
    " updated_at DATETIME NOT NULL"
    ")"
)

CREATE_MESSAGES = (
    "CREATE TABLE IF NOT EXISTS ai_messages ("
    " id VARCHAR(48) PRIMARY KEY,"
    " conversation_id VARCHAR(48) NOT NULL,"
    " role VARCHAR(16) NOT NULL,"
    " content TEXT NOT NULL DEFAULT '',"
    " status VARCHAR(16) NOT NULL DEFAULT 'COMPLETED',"
    " safety_label VARCHAR(24) NOT NULL DEFAULT 'NORMAL',"
    " client_message_id VARCHAR(64) NOT NULL DEFAULT '',"
    " used_context BOOLEAN NOT NULL DEFAULT 0,"
    " context_refs JSON NULL,"
    " error_class VARCHAR(32) NOT NULL DEFAULT '',"
    " model VARCHAR(64) NOT NULL DEFAULT '',"
    " duration_ms INTEGER NOT NULL DEFAULT 0,"
    " created_at DATETIME NOT NULL,"
    " CONSTRAINT uq_ai_msg_client UNIQUE (conversation_id, client_message_id)"
    ")"
)

CREATE_CONV_INDEX = (
    "CREATE INDEX ix_conv_user_status"
    " ON ai_conversations (user_id, status, last_message_at)"
)
CREATE_CONV_PATIENT_INDEX = "CREATE INDEX ix_conv_patient ON ai_conversations (patient_id)"
CREATE_MSG_INDEX = "CREATE INDEX ix_ai_msg_conv ON ai_messages (conversation_id, created_at)"


def _create_index(conn, table: str, index_name: str, sql: str) -> None:
    """建索引：仅在"索引已存在"时跳过，其余异常必须上抛，避免索引缺失仍标记成功。"""
    if has_index(conn, table, index_name):
        return
    conn.execute(text(sql))


@migration("0015_ai_conversations", "AI 会话与消息表")
def add_ai_conversations(conn) -> None:
    if not has_table(conn, "ai_conversations"):
        conn.execute(text(CREATE_CONVERSATIONS))
    if not has_table(conn, "ai_messages"):
        conn.execute(text(CREATE_MESSAGES))
    _create_index(conn, "ai_conversations", "ix_conv_user_status", CREATE_CONV_INDEX)
    _create_index(conn, "ai_conversations", "ix_conv_patient", CREATE_CONV_PATIENT_INDEX)
    _create_index(conn, "ai_messages", "ix_ai_msg_conv", CREATE_MSG_INDEX)
