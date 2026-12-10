"""陪诊师接单状态列（`available` / `paused`）。

新库由 `create_all` 建出；老库通过这里补列。
生产环境如果只跑迁移且是空库，`guides` 还不存在，这里必须跳过，
等 0008 的统一建表。
"""

from sqlalchemy import text

from app.core.migrations import add_column, has_index, has_table, migration


@migration("0002_guide_service_status", "陪诊师接单状态列")
def add_guide_service_status(conn) -> None:
    if not has_table(conn, "guides"):
        return
    add_column(
        conn, "guides", "service_status", "VARCHAR(16) NOT NULL DEFAULT 'available'"
    )
    if not has_index(conn, "guides", "ix_guides_service_status"):
        conn.execute(text("CREATE INDEX ix_guides_service_status ON guides (service_status)"))
