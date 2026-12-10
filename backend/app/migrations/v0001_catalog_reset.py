"""兼容旧目录三表（v0001，2026-12-10 改为无损策略）。

历史背景：旧实现 `hospitals` 带 `departments` JSON 列，业务却读 `data/directory.json`，
三张目录表从未被写入。第一版迁移直接 `DROP TABLE`，在 MySQL 上会因"先建新子表再删父表"
导致外键悬空，且没有备份、没有提示。

现在的策略是**原地兼容，不删任何表**：

1. 给 `hospitals` 补新列（`status`/`source`/`last_verified_at`），已存在则跳过；
2. 用旧 `verified` 标记回填 `status`（1 → active，0 → pending），保留原值；
3. 把旧 `departments` JSON 里列出的科室，落成 `hospital_branches` + `hospital_departments`；
4. 旧列（`departments`、`verified`、`distance_text`）保留不动，作为审计痕迹。

新库（无 `departments` 列）直接跳过；已应用过旧版 0001 的库不会重跑，不受影响。
"""

import json

from sqlalchemy import text

from app.core.migrations import add_column, has_column, has_table, migration

HOSPITAL_COLUMNS = (
    ("status", "VARCHAR(16) NOT NULL DEFAULT 'pending'"),
    ("source", "VARCHAR(120) NOT NULL DEFAULT ''"),
    ("last_verified_at", "DATETIME NULL"),
)


def load_departments(raw) -> list[str]:
    """把旧 `departments` 列（JSON 字符串/列表）解析成去重后的科室名。"""
    if raw in (None, "", b""):
        return []
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="ignore")
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            return []
    else:
        data = raw
    if not isinstance(data, list):
        return []
    result: list[str] = []
    for item in data:
        if isinstance(item, dict):
            name = str(item.get("name") or item.get("department") or "").strip()
        else:
            name = str(item).strip()
        if name and name not in result:
            result.append(name)
    return result


@migration("0001_catalog_reset", "兼容旧目录：补列、回填状态、科室 JSON 落表（不删数据）")
def reset_legacy_catalog(conn) -> None:
    if not has_table(conn, "hospitals") or not has_column(conn, "hospitals", "departments"):
        return

    for column, ddl in HOSPITAL_COLUMNS:
        add_column(conn, "hospitals", column, ddl)

    if has_column(conn, "hospitals", "verified"):
        conn.execute(
            text(
                "UPDATE hospitals SET status = CASE WHEN verified = 1 THEN 'active'"
                " ELSE 'pending' END"
            )
        )
    conn.execute(text("UPDATE hospitals SET source = 'legacy' WHERE source = ''"))

    # 新表还没建出来时先不落科室；0008 建表后会把这一步再补一遍
    if not has_table(conn, "hospital_branches") or not has_table(
        conn, "hospital_departments"
    ):
        return
    backfill_departments(conn)


def backfill_departments(conn) -> int:
    """把旧 `hospitals.departments` JSON 落成院区与科室，返回处理的医院数。

    幂等：院区/科室按固定 id 先查后插；旧列不存在时直接返回 0。
    """
    if not has_table(conn, "hospitals") or not has_column(conn, "hospitals", "departments"):
        return 0
    if not has_table(conn, "hospital_branches") or not has_table(
        conn, "hospital_departments"
    ):
        return 0

    rows = conn.execute(
        text("SELECT id, name, city, address, departments FROM hospitals")
    ).fetchall()
    for hospital_id, name, city, address, departments in rows:
        branch_id = f"{hospital_id}:main"
        if conn.execute(
            text("SELECT id FROM hospital_branches WHERE id = :id"), {"id": branch_id}
        ).first() is None:
            conn.execute(
                text(
                    "INSERT INTO hospital_branches"
                    " (id, hospital_id, name, address, city, district, latitude, longitude,"
                    "  coordinate_system, coordinate_source, coordinate_verified,"
                    "  coordinate_verified_at, service_status, last_verified_at, created_at)"
                    " VALUES (:id, :hospital_id, :name, :address, :city, '', NULL, NULL,"
                    "  'UNKNOWN', 'legacy_unverified', 0, NULL, 'active', NULL, CURRENT_TIMESTAMP)"
                ),
                {
                    "id": branch_id,
                    "hospital_id": hospital_id,
                    "name": "本部",
                    "address": address or "",
                    "city": city or "",
                },
            )
        for dept in load_departments(departments):
            dept_id = f"{branch_id}:{dept}"
            if conn.execute(
                text("SELECT id FROM hospital_departments WHERE id = :id"), {"id": dept_id}
            ).first() is None:
                conn.execute(
                    text(
                        "INSERT INTO hospital_departments"
                        " (id, branch_id, name, aliases, status, created_at)"
                        " VALUES (:id, :branch_id, :name, '[]', 'active', CURRENT_TIMESTAMP)"
                    ),
                    {"id": dept_id, "branch_id": branch_id, "name": dept},
                )
    return len(rows)
