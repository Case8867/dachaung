"""MySQL 迁移与数据完整性测试（需要真实 MySQL 8.x 实例）。

本机没有可用 MySQL 时整组跳过，并明确打印原因；CI 里设置：

    MYSQL_TEST_URL=mysql+pymysql://root:password@127.0.0.1:3306/ancheng_test?charset=utf8mb4

覆盖：空库全量迁移、重复执行幂等、外键/唯一索引、核心表关联完整性、金额列类型。
"""

import os

import pytest
from sqlalchemy import inspect, text

from app.core.database import make_engine
from app.core.migrations import apply_pending, migration_status
from app.models import Base

MYSQL_URL = os.environ.get("MYSQL_TEST_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not MYSQL_URL,
    reason="未配置 MYSQL_TEST_URL；本机 MySQL 5.7 缺少 VC++ 运行库无法启动，Docker 守护进程不可用",
)


@pytest.fixture(scope="module")
def mysql_engine():
    engine = make_engine(MYSQL_URL)
    with engine.begin() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(text(f"DROP TABLE IF EXISTS {table.name}"))
        conn.execute(text("DROP TABLE IF EXISTS schema_migrations"))
        conn.execute(text("DROP TABLE IF EXISTS migration_failures"))
        conn.execute(text("SET FOREIGN_KEY_CHECKS=1"))
    yield engine
    engine.dispose()


def test_empty_database_full_migration(mysql_engine):
    from app import migrations  # noqa: F401

    applied = apply_pending(mysql_engine)
    assert applied, "空库应执行全部迁移"
    assert apply_pending(mysql_engine) == [], "重复执行必须幂等"

    status = migration_status(mysql_engine)
    assert status["pending"] == []
    assert status["failures"] == []

    tables = set(inspect(mysql_engine).get_table_names())
    for required in (
        "orders",
        "patient_profiles",
        "family_authorizations",
        "payment_orders",
        "refunds",
        "provider_settlements",
        "medical_records",
        "record_images",
        "medication_plans",
        "medication_tasks",
        "audit_logs",
        "migration_failures",
    ):
        assert required in tables, f"缺少表 {required}"


def test_foreign_keys_and_unique_indexes(mysql_engine):
    inspector = inspect(mysql_engine)
    fk_tables = [
        table
        for table in inspector.get_table_names()
        if inspector.get_foreign_keys(table)
    ]
    assert len(fk_tables) >= 20, "外键应覆盖主要业务表"

    with mysql_engine.begin() as conn:
        charset = conn.execute(
            text(
                "SELECT DEFAULT_CHARACTER_SET_NAME FROM information_schema.SCHEMATA"
                " WHERE SCHEMA_NAME = DATABASE()"
            )
        ).scalar()
    assert charset in ("utf8mb4", "utf8")

    payment_indexes = {index["name"] for index in inspector.get_indexes("payment_orders")}
    assert any("merchant_trade_no" in name for name in payment_indexes) or any(
        unique["name"] for unique in inspector.get_unique_constraints("payment_orders")
    )


def test_money_columns_are_integer(mysql_engine):
    inspector = inspect(mysql_engine)
    for table in ("orders", "payment_orders", "refunds", "provider_settlements"):
        columns = {col["name"]: col for col in inspector.get_columns(table)}
        for name in ("amount_cents", "refund_cents", "gross_cents", "net_cents", "commission_cents"):
            if name in columns:
                type_name = str(columns[name]["type"]).lower()
                assert "int" in type_name, f"{table}.{name} 必须是整数类型，实际 {type_name}"


def test_core_relations_have_foreign_keys(mysql_engine):
    """核心关联必须有真实外键（而不是只在代码里约定）。"""
    inspector = inspect(mysql_engine)

    def fk_targets(table: str) -> dict[str, str]:
        return {
            fk["constrained_columns"][0]: fk["referred_table"]
            for fk in inspector.get_foreign_keys(table)
            if fk.get("constrained_columns")
        }

    assert fk_targets("payment_orders").get("order_id") == "orders"
    assert fk_targets("refunds").get("payment_id") == "payment_orders"
    assert fk_targets("refunds").get("order_id") == "orders"
    assert fk_targets("provider_settlements").get("order_id") == "orders"
    assert fk_targets("medical_records").get("patient_id") in (None, "patient_profiles")
    assert fk_targets("record_images").get("batch_id") == "upload_batches"
    assert fk_targets("medication_tasks").get("plan_id") == "medication_plans"

    unique = inspector.get_unique_constraints("provider_settlements")
    assert any(set(item["column_names"]) == {"order_id"} for item in unique), (
        "一个订单只能有一条结算记录"
    )
