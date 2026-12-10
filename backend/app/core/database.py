from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import BASE_DIR, get_settings

settings = get_settings()
database_url = settings.database_url

connect_args: dict = {}
engine_kwargs: dict = {}
if database_url.startswith("sqlite"):
    connect_args["check_same_thread"] = False
    if ":memory:" in database_url:
        engine_kwargs["poolclass"] = StaticPool
    else:
        suffix = database_url.split("sqlite:///", 1)[-1]
        if not Path(suffix).is_absolute():
            database_url = f"sqlite:///{BASE_DIR / suffix}"
elif database_url.startswith("mysql"):
    # 生产 MySQL：连接被服务端断开后自动重连，避免首个请求报 Lost connection
    engine_kwargs["pool_pre_ping"] = True
    engine_kwargs["pool_recycle"] = 1800
    if "charset=" not in database_url:
        database_url += ("&" if "?" in database_url else "?") + "charset=utf8mb4"

engine = create_engine(database_url, connect_args=connect_args, echo=False, **engine_kwargs)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def supports_row_locks(db) -> bool:
    """MySQL/PostgreSQL 支持 SELECT ... FOR UPDATE；SQLite 不支持也不必要。"""
    bind = db.get_bind()
    return getattr(bind.dialect, "name", "") in ("mysql", "postgresql")


def get_locked(db, model, pk: str):
    """按主键取行并加排他锁（并发支付/退款/结算时串行化）。"""
    if supports_row_locks(db):
        return db.get(model, pk, with_for_update=True)
    return db.get(model, pk)


def make_engine(url: str) -> Engine:
    """按 URL 造引擎，供迁移 CLI 与 MySQL 测试使用（不污染全局 engine）。"""
    kwargs: dict = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url:
            kwargs["poolclass"] = StaticPool
    if url.startswith("mysql"):
        kwargs["pool_pre_ping"] = True
        if "charset=" not in url:
            url += ("&" if "?" in url else "?") + "charset=utf8mb4"
    return create_engine(url, echo=False, **kwargs)


def init_db() -> None:
    """开发/测试用：建表 + 应用待执行迁移（生产请用 `scripts/db_migrate.py upgrade`）。

    顺序：create_all → 迁移 → create_all。
    - 新库：第一次 create_all 建出完整结构，迁移检测到结构已存在而跳过；
    - 老库：第一次 create_all 只补缺失的表，迁移负责补列与数据兼容；
    - 第二次 create_all 把迁移期间新建的表补回来（代价只是一次元数据比对）。
    """
    from app import migrations  # noqa: F401  # 导入即注册迁移
    from app.core.migrations import apply_pending
    from app.models import Base as ModelBase  # noqa: F401  # 确保模型已注册

    if settings.auto_create_tables:
        ModelBase.metadata.create_all(bind=engine)
    apply_pending(engine)
    if settings.auto_create_tables:
        ModelBase.metadata.create_all(bind=engine)
