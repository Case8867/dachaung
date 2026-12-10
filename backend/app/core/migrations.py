"""无外部依赖的轻量数据库迁移运行器。

为什么不用 Alembic：当前开发/部署环境无法安装新依赖，而
`Base.metadata.create_all` 只会新建缺失的表、不会给已有表补列。
这里用最小约定提供同样的能力：

- 一个迁移 = 一个唯一 id + 一个接收 SQLAlchemy ``Connection`` 的函数；
- 迁移必须**幂等**：先用 ``has_table`` / ``has_column`` 判断，再动手；
- 已执行的 id 记录在 ``schema_migrations``，重复启动不会重跑；
- 每次迁移单独提交（MySQL DDL 隐式提交，不做跨迁移事务假设）。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection, Engine

REGISTRY_TABLE = "schema_migrations"
FAILURES_TABLE = "migration_failures"


@dataclass(frozen=True)
class Migration:
    id: str
    description: str
    apply: Callable[[Connection], None]


MIGRATIONS: list[Migration] = []
_IDS: set[str] = set()


def migration(migration_id: str, description: str) -> Callable:
    """注册一个迁移。id 建议使用 `0001_xxx` 递增前缀保证顺序。"""

    def register(func: Callable[[Connection], None]) -> Callable[[Connection], None]:
        if migration_id in _IDS:
            raise RuntimeError(f"迁移 id 重复：{migration_id}")
        _IDS.add(migration_id)
        MIGRATIONS.append(Migration(migration_id, description, func))
        return func

    return register


def has_table(conn: Connection, table: str) -> bool:
    return inspect(conn).has_table(table)


def has_column(conn: Connection, table: str, column: str) -> bool:
    if not has_table(conn, table):
        return False
    return any(col["name"] == column for col in inspect(conn).get_columns(table))


def add_column(conn: Connection, table: str, column: str, ddl: str) -> bool:
    """补列；已存在时直接返回 False。``ddl`` 例：``VARCHAR(32) NULL``。"""
    if has_column(conn, table, column):
        return False
    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
    return True


def has_index(conn: Connection, table: str, index_name: str) -> bool:
    if not has_table(conn, table):
        return False
    return any(item["name"] == index_name for item in inspect(conn).get_indexes(table))


def ensure_registry(conn: Connection) -> None:
    conn.execute(
        text(
            f"CREATE TABLE IF NOT EXISTS {REGISTRY_TABLE} ("
            "id VARCHAR(64) PRIMARY KEY, "
            "description VARCHAR(200) NOT NULL DEFAULT '', "
            "applied_at VARCHAR(32) NOT NULL"
            ")"
        )
    )


def applied_ids(conn: Connection) -> set[str]:
    ensure_registry(conn)
    rows = conn.execute(text(f"SELECT id FROM {REGISTRY_TABLE}")).fetchall()
    return {row[0] for row in rows}


MIGRATION_LOCK_NAME = "ancheng_schema_migrations"


def _apply_pending(
    engine: Engine, pending: Sequence[Migration]
) -> list[str]:
    applied: list[str] = []
    with engine.begin() as conn:
        done = applied_ids(conn)
    for item in pending:
        if item.id in done:
            continue
        try:
            with engine.begin() as conn:
                item.apply(conn)
                conn.execute(
                    text(
                        f"INSERT INTO {REGISTRY_TABLE} (id, description, applied_at)"
                        " VALUES (:id, :description, :applied_at)"
                    ),
                    {
                        "id": item.id,
                        "description": item.description,
                        "applied_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    },
                )
        except Exception as exc:  # 记录准确的失败信息后继续抛出
            record_failure(engine, item.id, f"{type(exc).__name__}: {exc}")
            raise
        applied.append(item.id)
    return applied


def apply_pending(
    engine: Engine, migrations: Sequence[Migration] | None = None
) -> list[str]:
    """按注册顺序应用未执行的迁移，返回本次真正执行的 id 列表。

    MySQL 下用 `GET_LOCK` 串行化并发迁移（两个发布进程同时跑时只有一个能改结构）；
    第二个进程拿到锁后会重新读取 `schema_migrations`，跳过已完成的迁移。
    """
    pending = list(migrations if migrations is not None else MIGRATIONS)
    if engine.dialect.name != "mysql":
        return _apply_pending(engine, pending)

    with engine.connect() as lock_conn:
        acquired = bool(
            lock_conn.execute(
                text("SELECT GET_LOCK(:name, 60)"), {"name": MIGRATION_LOCK_NAME}
            ).scalar()
        )
        if not acquired:
            raise RuntimeError("另一个迁移进程正在执行，请稍后重试")
        try:
            return _apply_pending(engine, pending)
        finally:
            try:
                lock_conn.execute(
                    text("SELECT RELEASE_LOCK(:name)"), {"name": MIGRATION_LOCK_NAME}
                )
            except Exception:  # noqa: BLE001
                pass


def pending_ids(engine: Engine, migrations: Iterable[Migration] | None = None) -> list[str]:
    with engine.begin() as conn:
        done = applied_ids(conn)
    source = migrations if migrations is not None else MIGRATIONS
    return [item.id for item in source if item.id not in done]


def ensure_failures(conn: Connection) -> None:
    conn.execute(
        text(
            f"CREATE TABLE IF NOT EXISTS {FAILURES_TABLE} ("
            "id VARCHAR(64) PRIMARY KEY, "
            "migration_id VARCHAR(64) NOT NULL, "
            "error VARCHAR(2000) NOT NULL, "
            "attempted_at VARCHAR(32) NOT NULL"
            ")"
        )
    )


def record_failure(engine: Engine, migration_id: str, error: str) -> None:
    """迁移失败时单独写一条失败记录（不影响后续排查，也不会被回滚）。"""
    with engine.begin() as conn:
        ensure_failures(conn)
        conn.execute(
            text(
                f"INSERT INTO {FAILURES_TABLE} (id, migration_id, error, attempted_at)"
                " VALUES (:id, :migration_id, :error, :attempted_at)"
            ),
            {
                "id": f"fail-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}",
                "migration_id": migration_id,
                "error": error[:1900],
                "attempted_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        )


def migration_status(engine: Engine) -> dict[str, object]:
    """给 CLI / 运维用：已应用、待执行、最近失败。"""
    with engine.begin() as conn:
        done = applied_ids(conn)
        ensure_failures(conn)
        failures = conn.execute(
            text(
                f"SELECT migration_id, error, attempted_at FROM {FAILURES_TABLE}"
                " ORDER BY attempted_at DESC LIMIT 10"
            )
        ).fetchall()
    ordered = [item.id for item in MIGRATIONS]
    return {
        "applied": [item for item in ordered if item in done],
        "pending": [item for item in ordered if item not in done],
        "unknown": sorted(done - set(ordered)),
        "failures": [
            {"migrationId": row[0], "error": row[1], "attemptedAt": row[2]} for row in failures
        ],
    }
