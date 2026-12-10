"""M7.2：退款与结算状态分离所需的列。

- `refunds`：区分"已提交申请"与"渠道确认成功"，并记录失败原因与渠道退款单号；
- `provider_settlements`：把"内部应付账本"与"实际出款"拆成两组字段，
  `status` 只表示账本状态，`payout_status` 表示是否真的打款。

全部用 add_column（已存在则跳过），SQLite / MySQL 通用。
"""

from app.core.migrations import add_column, has_table, migration

REFUND_COLUMNS = (
    ("channel_refund_id", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("confirmed_at", "DATETIME NULL"),
    ("failure_reason", "VARCHAR(200) NOT NULL DEFAULT ''"),
)

SETTLEMENT_COLUMNS = (
    ("payout_status", "VARCHAR(16) NOT NULL DEFAULT 'UNPAID'"),
    ("payout_ref", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("payout_channel", "VARCHAR(32) NOT NULL DEFAULT ''"),
    ("paid_out_at", "DATETIME NULL"),
)


@migration("0009_refund_payout_states", "退款确认状态与结算出款字段")
def add_refund_payout_columns(conn) -> None:
    if has_table(conn, "refunds"):
        for column, ddl in REFUND_COLUMNS:
            add_column(conn, "refunds", column, ddl)
    if has_table(conn, "provider_settlements"):
        for column, ddl in SETTLEMENT_COLUMNS:
            add_column(conn, "provider_settlements", column, ddl)
