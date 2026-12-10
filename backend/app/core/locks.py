"""具名互斥锁与任务锁。

- MySQL：连接级 `GET_LOCK`，多实例部署时只有一个进程能拿锁；
- SQLite：进程内具名互斥锁（`threading.Lock` 注册表），用于本地/测试的多线程串行化。
"""

from __future__ import annotations

import threading
from contextlib import contextmanager

from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import engine

LOCK_NAME = "ancheng_jobs_tick"

# 进程内锁注册表：不同名字互不阻塞，同名字互斥。
# 由 _LOCKS_GUARD 保护，避免并发创建同一把锁对象。
_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def _local_lock(name: str) -> threading.Lock:
    key = "local_" + (name or "unknown")
    with _LOCKS_GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _LOCKS[key] = lock
        return lock


@contextmanager
def named_lock(name: str, timeout_seconds: int = 5):
    """通用具名互斥锁。

    - MySQL：连接级 `GET_LOCK`；
    - SQLite：进程内 `threading.Lock`，不同锁名互不影响，同锁名并发互斥。

    拿不到锁时 `yield False`，由调用方决定是否返回 409。
    """
    settings = get_settings()
    if not settings.database_url.startswith("mysql"):
        lock = _local_lock(name)
        acquired = lock.acquire(timeout=max(0, timeout_seconds))
        try:
            yield acquired
        finally:
            if acquired:
                lock.release()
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

    SQLite 单进程不需要（保持既有行为：直接放行）；MySQL 用连接级 GET_LOCK。
    """
    settings = get_settings()
    if not settings.database_url.startswith("mysql"):
        yield True
        return
    name = ("ancheng_provider_" + (guide_id or "unknown"))[:64]
    conn = engine.connect()
    acquired = False
    try:
        acquired = bool(
            conn.execute(
                text("SELECT GET_LOCK(:name, :timeout)"),
                {"name": name, "timeout": timeout_seconds},
            ).scalar()
        )
        yield acquired
    finally:
        if acquired:
            try:
                conn.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": name})
            except Exception:  # noqa: BLE001
                pass
        conn.close()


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
