"""数据完整性检查规则（M7.2）。

只检查跨表关联与金额口径，不检查业务状态机。返回 `{检查名: [问题 id]}`；
工具 `tools/check-data-integrity.py` 与 pytest 共用同一套规则。
"""

from sqlalchemy import text

WARNING_CHECKS = {"orders.paid_without_payment"}
# 旧库历史订单可能线下收款、没有 payment_orders 记录（迁移按状态补的 PAID），
# 这类只作为警告列出，不阻断发布；新订单仍应每笔都有支付记录。

CHECKS: tuple[tuple[str, str], ...] = (
    (
        "orders.patient_id_orphan",
        "SELECT id FROM orders WHERE patient_id IS NOT NULL AND patient_id <> ''"
        " AND patient_id NOT IN (SELECT id FROM patient_profiles)",
    ),
    (
        "orders.owner_missing",
        "SELECT o.id FROM orders o WHERE o.owner_id NOT IN (SELECT id FROM users)",
    ),
    (
        "orders.negative_amount",
        "SELECT id FROM orders WHERE amount_cents < 0 OR upgrade_amount_cents < 0",
    ),
    (
        "orders.paid_without_payment",
        "SELECT o.id FROM orders o WHERE o.payment_status = 'PAID' AND NOT EXISTS ("
        " SELECT 1 FROM payment_orders p WHERE p.order_id = o.id AND p.status IN"
        " ('PAID','PARTIALLY_REFUNDED','REFUND_PENDING','REFUNDED'))",
    ),
    (
        "payments.negative_amount",
        "SELECT id FROM payment_orders WHERE amount_cents < 0",
    ),
    (
        "payments.paid_without_time",
        "SELECT id FROM payment_orders WHERE status = 'PAID' AND paid_at IS NULL",
    ),
    (
        "refunds.orphan_payment",
        "SELECT r.id FROM refunds r WHERE r.payment_id NOT IN (SELECT id FROM payment_orders)",
    ),
    (
        "refunds.exceed_payment",
        "SELECT r.payment_id FROM refunds r JOIN payment_orders p ON p.id = r.payment_id"
        " GROUP BY r.payment_id, p.amount_cents HAVING SUM(r.amount_cents) > p.amount_cents",
    ),
    (
        "settlements.gross_mismatch",
        "SELECT id FROM provider_settlements WHERE gross_cents <> commission_cents + net_cents",
    ),
    (
        "settlements.provider_missing",
        "SELECT id FROM provider_settlements WHERE provider_id NOT IN (SELECT id FROM guides)",
    ),
    (
        "settlements.paid_without_ref",
        "SELECT id FROM provider_settlements WHERE payout_status = 'PAID'"
        " AND (payout_ref = '' OR paid_out_at IS NULL)",
    ),
    (
        "settlements.settled_without_payout",
        "SELECT id FROM provider_settlements WHERE status = 'SETTLED'"
        " AND payout_status <> 'PAID'",
    ),
    (
        "records.patient_orphan",
        "SELECT id FROM medical_records WHERE patient_id IS NOT NULL AND patient_id <> ''"
        " AND patient_id NOT IN (SELECT id FROM patient_profiles)",
    ),
    (
        "record_images.record_orphan",
        "SELECT id FROM record_images WHERE record_id IS NOT NULL AND record_id <> ''"
        " AND record_id NOT IN (SELECT id FROM medical_records)",
    ),
    (
        "medication_tasks.plan_orphan",
        "SELECT id FROM medication_tasks WHERE plan_id NOT IN (SELECT id FROM medication_plans)",
    ),
    (
        "family_authorizations.orphan",
        "SELECT id FROM family_authorizations WHERE patient_id NOT IN"
        " (SELECT id FROM patient_profiles) OR grantee_user_id NOT IN (SELECT id FROM users)",
    ),
    (
        "audit_logs.actor_missing",
        "SELECT id FROM audit_logs WHERE actor_id <> '' AND actor_id NOT IN (SELECT id FROM users)",
    ),
)


def run_checks(conn) -> dict[str, list[str]]:
    """在给定连接/Session 上执行全部检查；表不存在时跳过该检查。"""
    from sqlalchemy import inspect

    bind = conn.get_bind() if hasattr(conn, "get_bind") else conn
    dialect = bind.dialect.name
    if dialect == "sqlite":
        existing = {
            row[0]
            for row in conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='table'")
            ).fetchall()
        }
    else:
        existing = set(inspect(bind).get_table_names())

    problems: dict[str, list[str]] = {}
    for name, sql in CHECKS:
        table = sql.split("FROM ", 1)[1].split()[0].strip("(")
        if table not in existing:
            continue
        rows = conn.execute(text(sql)).fetchall()
        if rows:
            problems[name] = [str(row[0]) for row in rows][:20]
    return problems
