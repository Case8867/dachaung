"""M7.2.9：保存订单创建时明确选择的院区名称。

历史订单保留空字符串，不回填推测的院区；新订单由后端按 branch_id 写入核验后的院区名称。
"""
from app.core.migrations import add_column, has_table, migration


@migration("0016_order_branch_name", "订单保存明确选择的院区名称")
def add_order_branch_name(conn) -> None:
    if has_table(conn, "orders"):
        add_column(
            conn,
            "orders",
            "hospital_branch_name",
            "VARCHAR(64) NOT NULL DEFAULT ''",
        )
