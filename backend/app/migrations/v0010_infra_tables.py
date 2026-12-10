"""补齐 M7.2.2 基础设施表（下载令牌、任务心跳、备份记录）。

模型表由 `create_all` 建出；这里在迁移里再补一次，保证生产"只跑迁移"也能建表。
"""

from app.core.migrations import migration


@migration("0010_infra_tables", "下载令牌/任务心跳/备份记录表")
def ensure_infra_tables(conn) -> None:
    from app.models import Base

    Base.metadata.create_all(bind=conn)
