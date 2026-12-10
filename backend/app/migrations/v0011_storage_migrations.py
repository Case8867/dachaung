"""M7.2.2 增量表：存量文件迁移记录。"""

from app.core.migrations import migration


@migration("0011_storage_migrations", "存量文件迁移记录表")
def ensure_storage_migrations(conn) -> None:
    from app.models import Base

    Base.metadata.create_all(bind=conn)
