from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine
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


def init_db() -> None:
    """建表 + 应用待执行的迁移。

    顺序：create_all → 迁移 → create_all。
    - 新库：第一次 create_all 就建出完整结构，迁移检测到结构已存在而跳过；
    - 老库：第一次 create_all 只补缺失的表，迁移负责补列/重建表；
    - 第二次 create_all 把迁移刚重建的表补回来（代价只是一次元数据比对）。
    ``AUTO_CREATE_TABLES=false``（生产）时只跑迁移，由发布流程显式执行。
    """
    from app import migrations  # noqa: F401  # 导入即注册迁移
    from app.core.migrations import apply_pending
    from app.models import Base as ModelBase  # noqa: F401  # 确保模型已注册

    if settings.auto_create_tables:
        ModelBase.metadata.create_all(bind=engine)
    apply_pending(engine)
    if settings.auto_create_tables:
        ModelBase.metadata.create_all(bind=engine)
