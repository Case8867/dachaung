"""订单交易字段与九态迁移（M2）。

1. 给 `orders` 补套餐/金额/分状态/时间戳列，给 `order_events` 补结构化履约列；
2. 把旧的 5 态迁移为手册的 9 态；
3. 历史订单金额由预算区间中值回填（元 → 分），只为对账展示，不作为计费依据。
"""

from sqlalchemy import text

from app.core.migrations import add_column, has_column, has_table, migration

ORDER_COLUMNS = (
    ("expected_meet_time", "DATETIME NULL"),
    ("departure_address", "VARCHAR(255) NOT NULL DEFAULT ''"),
    ("patient_needs", "VARCHAR(120) NOT NULL DEFAULT ''"),
    ("package_id", "VARCHAR(48) NOT NULL DEFAULT ''"),
    ("package_version_id", "VARCHAR(48) NOT NULL DEFAULT ''"),
    ("amount_cents", "INTEGER NOT NULL DEFAULT 0"),
    ("upgrade_amount_cents", "INTEGER NOT NULL DEFAULT 0"),
    ("payment_status", "VARCHAR(24) NOT NULL DEFAULT 'UNPAID'"),
    ("registration_status", "VARCHAR(16) NOT NULL DEFAULT 'NOT_STARTED'"),
    ("settlement_status", "VARCHAR(24) NOT NULL DEFAULT ''"),
    ("provider_pick_mode", "VARCHAR(16) NOT NULL DEFAULT 'platform'"),
    ("summary_share_consent", "BOOLEAN NOT NULL DEFAULT 0"),
    ("provider_upload_consent", "BOOLEAN NOT NULL DEFAULT 0"),
    ("medication_pickup_consent", "BOOLEAN NOT NULL DEFAULT 0"),
    ("accept_at", "DATETIME NULL"),
    ("pay_deadline_at", "DATETIME NULL"),
    ("paid_at", "DATETIME NULL"),
    ("service_started_at", "DATETIME NULL"),
    ("completed_at", "DATETIME NULL"),
)

EVENT_COLUMNS = (
    ("event_type", "VARCHAR(32) NOT NULL DEFAULT ''"),
    ("actor_id", "VARCHAR(48) NOT NULL DEFAULT ''"),
    ("source", "VARCHAR(16) NOT NULL DEFAULT 'system'"),
    ("latitude", "FLOAT NULL"),
    ("longitude", "FLOAT NULL"),
    ("accuracy", "FLOAT NULL"),
    ("abnormal_reason", "VARCHAR(200) NOT NULL DEFAULT ''"),
    ("payload_json", "JSON NULL"),
)

LEGACY_STATUS = {
    "pending": "WAIT_PROVIDER",
    "accepted": "WAIT_PAYMENT",
    "serving": "IN_SERVICE",
    "completed": "COMPLETED",
    "cancelled": "CANCELLED",
}


@migration("0004_order_trade", "订单套餐/金额/分状态列与九态迁移")
def migrate_order_trade(conn) -> None:
    if not has_table(conn, "orders"):
        return
    for column, ddl in ORDER_COLUMNS:
        add_column(conn, "orders", column, ddl)
    if has_table(conn, "order_events"):
        for column, ddl in EVENT_COLUMNS:
            add_column(conn, "order_events", column, ddl)

    for legacy, current in LEGACY_STATUS.items():
        conn.execute(
            text("UPDATE orders SET status = :new WHERE status = :old"),
            {"new": current, "old": legacy},
        )

    backfill_legacy_amounts(conn)
    # 历史上"已接单/服务中/已完成"的订单视为已收款，避免被超时任务关闭
    conn.execute(
        text(
            "UPDATE orders SET payment_status = 'PAID', paid_at = accept_at"
            " WHERE status IN ('IN_SERVICE', 'PENDING_CONFIRM', 'COMPLETED')"
            " AND payment_status = 'UNPAID'"
        )
    )


def backfill_legacy_amounts(conn) -> int:
    """用旧预算区间中值回填 `amount_cents`（元 → 分），返回回填行数。

    不用 `CAST(... AS INTEGER)`：MySQL 只接受 `SIGNED`，而 SQLite 只接受 `INTEGER`。
    改为在 Python 里做整数运算，两种数据库结果一致，也便于单测。
    """
    if not has_table(conn, "orders"):
        return 0
    if not has_column(conn, "orders", "budget_min") or not has_column(
        conn, "orders", "budget_max"
    ):
        return 0
    rows = conn.execute(
        text(
            "SELECT id, budget_min, budget_max FROM orders"
            " WHERE amount_cents = 0 AND budget_max > 0"
        )
    ).fetchall()
    filled = 0
    for order_id, budget_min, budget_max in rows:
        try:
            cents = (int(budget_min or 0) + int(budget_max or 0)) * 50
        except (TypeError, ValueError):
            continue
        if cents <= 0:
            continue
        conn.execute(
            text("UPDATE orders SET amount_cents = :cents WHERE id = :id"),
            {"cents": cents, "id": order_id},
        )
        filled += 1
    return filled
