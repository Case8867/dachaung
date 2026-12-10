"""重建目录三表。

旧实现里 `hospitals` 带 `departments` JSON 列，而业务实际读 `data/directory.json`，
三张目录表（hospitals / doctors / guide_hospitals）从未被写入过。
新结构把院区、科室、挂号渠道拆成独立表，无法用补列表达，因此直接重建：

- 旧表存在且带 `departments` 列 → 删除三张空表，`init_db` 的第二次 `create_all` 重建；
- 新库（已按新模型建表）→ 检测不到旧列，跳过。
"""

from sqlalchemy import text

from app.core.migrations import has_column, has_table, migration

LEGACY_TABLES = ("guide_hospitals", "doctors", "hospitals")


def _drop(conn, name: str) -> None:
    if not has_table(conn, name):
        return
    if conn.dialect.name == "mysql":
        previous = conn.execute(text("SELECT @@FOREIGN_KEY_CHECKS")).scalar()
        conn.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        conn.execute(text(f"DROP TABLE {name}"))
        conn.execute(text(f"SET FOREIGN_KEY_CHECKS={int(previous or 1)}"))
        return
    conn.execute(text(f"DROP TABLE {name}"))


@migration("0001_reset_legacy_catalog", "重建从未写入的目录三表（院区/科室/渠道拆表）")
def reset_legacy_catalog(conn) -> None:
    if not has_table(conn, "hospitals") or not has_column(conn, "hospitals", "departments"):
        return
    for name in LEGACY_TABLES:
        _drop(conn, name)
