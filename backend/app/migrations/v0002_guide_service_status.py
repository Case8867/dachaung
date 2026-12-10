"""陪诊师接单状态列（`available` / `paused`）。

新库由 `create_all` 建出；老库通过这里补列，保证"暂停接单"可落地。
"""

from sqlalchemy import text

from app.core.migrations import add_column, has_index, migration


@migration("0002_guide_service_status", "陪诊师接单状态列")
def add_guide_service_status(conn) -> None:
    add_column(
        conn, "guides", "service_status", "VARCHAR(16) NOT NULL DEFAULT 'available'"
    )
    if not has_index(conn, "guides", "ix_guides_service_status"):
        conn.execute(text("CREATE INDEX ix_guides_service_status ON guides (service_status)"))
