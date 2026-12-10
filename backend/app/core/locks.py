"""任务进程互斥锁。

- MySQL：使用连接级 `GET_LOCK`，多实例部署时只有一个进程能拿锁；
- SQLite：开发单进程，直接返回可用（不假装有分布式锁）。

锁按 tick 持有，拿不到就跳过本轮，避免重复发通知/重复结算。
"""

from __future__ import annotations

from contextlib import contextmanager

from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import engine

LOCK_NAME = "ancheng_jobs_tick"


@contextmanager
def named_lock(name: str, timeout_seconds: int = 5):
    """通用具名互斥锁：MySQL 走 `GET_LOCK`，SQLite 单进程直接放行。

    用于按业务对象串行化（例如同一 AI 会话同时只允许一条消息在生成）。
    拿不到锁时 `yield False`，由调用方返回 409。
    """
    settings = get_settings()
    if not settings.database_url.startswith("mysql"):
        # SQLite 仅本地/测试使用，单进程；不假装有分布式锁
        yield True
        return
    key = ("ancheng_" + (name or "unknown"))[:64]
    conn = engine.connect()
    acquired = False
    try:
        acquired = bool(
            conn.execute(
                text("SELECT GET_LOCK(:name, :timeout)"),
                {"name": key, "timeout": timeout_seconds},
            ).scalar()
        )
        yield acquired
    finally:
        if acquired:
            try:
                conn.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": key})
            except Exception:  # noqa: BLE001 - 释放失败不应掩盖主流程
                pass
        conn.close()


@contextmanager
def provider_lock(guide_id: str, timeout_seconds: int = 5):
    """按陪诊师串行化接单：避免同一人被并发分配多单。

    SQLite 单进程不需要；MySQL 用连接级 GET_LOCK。
    """
    with named_lock("provider_" + (guide_id or "unknown"), timeout_seconds) as acquired:
        yield acquired


@contextmanager
def job_lock(name: str = LOCK_NAME):
    settings = get_settings()
    if not settings.database_url.startswith("mysql"):
        # SQLite 仅用于本地/测试，单进程运行；生产必须用 MySQL 的 GET_LOCK
        yield True
        return

    conn = engine.connect()
    acquired = False
    try:
        acquired = bool(conn.execute(text("SELECT GET_LOCK(:name, 0)"), {"name": name}).scalar())
        yield acquired
    finally:
        if acquired:
            try:
                conn.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": name})
            except Exception:  # noqa: BLE001 - 释放失败不应掩盖主流程
                pass
        conn.close()
