"""员工岗位与审计表（M6）。"""

from sqlalchemy import text

from app.core.migrations import add_column, has_table, migration


@migration("0007_staff_and_audit", "员工岗位列（审计表由 create_all 建出）")
def add_staff_role(conn) -> None:
    if not has_table(conn, "users"):
        return
    add_column(conn, "users", "staff_role", "VARCHAR(16) NOT NULL DEFAULT ''")
    conn.execute(text("UPDATE users SET staff_role = '' WHERE staff_role IS NULL"))
