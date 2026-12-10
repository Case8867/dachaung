"""履约与售后字段、取药凭证与投诉表（M3）。"""

from sqlalchemy import text

from app.core.migrations import add_column, has_column, has_table, migration

ORDER_COLUMNS = (
    ("late_stage", "INTEGER NOT NULL DEFAULT 0"),
    ("rematch_at", "DATETIME NULL"),
    ("cs_handoff_at", "DATETIME NULL"),
    ("cancel_stage", "VARCHAR(24) NOT NULL DEFAULT ''"),
    ("refund_cents", "INTEGER NOT NULL DEFAULT 0"),
)


@migration("0005_fulfillment", "履约与售后：迟到/重匹配/退款阶段字段")
def add_fulfillment_columns(conn) -> None:
    if not has_table(conn, "orders"):
        return
    for column, ddl in ORDER_COLUMNS:
        add_column(conn, "orders", column, ddl)
    # 已完成的订单补一条完成时间，便于对账与报表
    if has_column(conn, "orders", "completed_at"):
        conn.execute(
            text(
                "UPDATE orders SET completed_at = updated_at"
                " WHERE status = 'COMPLETED' AND completed_at IS NULL"
            )
        )
