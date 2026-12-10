"""M7.2.5：交易与状态一致性修复所需字段。

- `orders.pre_aftersale_status`：进入售后前的主状态，供投诉/售后处理后精确恢复；
- `provider_settlements.refunded_cents`：已生效退款累计额，用于按"已支付−已退"重算可结算金额。

均为补列、幂等、可重跑；不改动任何历史业务数据。
"""

from app.core.migrations import add_column, has_table, migration

ORDER_COLUMNS = (
    ("pre_aftersale_status", "VARCHAR(16) NOT NULL DEFAULT ''"),
)

SETTLEMENT_COLUMNS = (
    ("refunded_cents", "INTEGER NOT NULL DEFAULT 0"),
)


@migration("0013_consistency_fixes", "售后原状态与结算已退额字段")
def add_consistency_columns(conn) -> None:
    if has_table(conn, "orders"):
        for column, ddl in ORDER_COLUMNS:
            add_column(conn, "orders", column, ddl)
    if has_table(conn, "provider_settlements"):
        for column, ddl in SETTLEMENT_COLUMNS:
            add_column(conn, "provider_settlements", column, ddl)
