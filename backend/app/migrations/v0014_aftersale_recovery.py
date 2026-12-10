"""M7.2.6：售后来源与出款后退款追偿台账。"""

from sqlalchemy import text

from app.core.migrations import add_column, has_column, has_table, migration

ORDER_COLUMNS = (
    ("aftersale_source", "VARCHAR(24) NOT NULL DEFAULT ''"),
)

CREATE_RECOVERIES = (
    "CREATE TABLE IF NOT EXISTS settlement_recoveries ("
    " id VARCHAR(48) PRIMARY KEY,"
    " settlement_id VARCHAR(48) NOT NULL,"
    " refund_id VARCHAR(48) NOT NULL,"
    " order_id VARCHAR(48) NOT NULL,"
    " provider_id VARCHAR(48) NOT NULL DEFAULT '',"
    " amount_cents INTEGER NOT NULL,"
    " status VARCHAR(16) NOT NULL DEFAULT 'PENDING',"
    " recovered_at DATETIME NULL,"
    " note VARCHAR(200) NOT NULL DEFAULT '',"
    " created_at DATETIME NOT NULL,"
    " CONSTRAINT uq_recovery_refund UNIQUE (settlement_id, refund_id)"
    ")"
)


@migration("0014_aftersale_recovery", "售后来源字段与结算追偿台账")
def add_aftersale_recovery(conn) -> None:
    if has_table(conn, "orders"):
        for column, ddl in ORDER_COLUMNS:
            add_column(conn, "orders", column, ddl)
    if not has_table(conn, "settlement_recoveries"):
        conn.execute(text(CREATE_RECOVERIES))
    elif not has_column(conn, "settlement_recoveries", "status"):
        # 极端情况下表被半途创建：补齐关键列
        add_column(conn, "settlement_recoveries", "status", "VARCHAR(16) NOT NULL DEFAULT 'PENDING'")
