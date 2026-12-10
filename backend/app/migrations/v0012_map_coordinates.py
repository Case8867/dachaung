"""M7.2.3：坐标治理与地图展示所需字段。

- `hospital_branches` 增加坐标系/来源/核验状态（不猜测、不批量转换）；
- `orders` 保存下单时的医院坐标快照（无有效坐标时留空）；
- 旧数据不做任何坐标转换，统一标记为 UNKNOWN、未核验。
"""

from sqlalchemy import text

from app.core.migrations import add_column, has_table, migration

BRANCH_COLUMNS = (
    ("coordinate_system", "VARCHAR(16) NOT NULL DEFAULT 'UNKNOWN'"),
    ("coordinate_source", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("coordinate_verified", "BOOLEAN NOT NULL DEFAULT 0"),
    ("coordinate_verified_at", "DATETIME NULL"),
)

ORDER_COLUMNS = (
    ("hospital_latitude", "FLOAT NULL"),
    ("hospital_longitude", "FLOAT NULL"),
    ("hospital_coordinate_system", "VARCHAR(16) NOT NULL DEFAULT ''"),
    ("hospital_branch_id", "VARCHAR(48) NOT NULL DEFAULT ''"),
)


@migration("0012_map_coordinates", "院区坐标系元数据与订单医院坐标快照")
def add_map_coordinates(conn) -> None:
    if has_table(conn, "hospital_branches"):
        for column, ddl in BRANCH_COLUMNS:
            add_column(conn, "hospital_branches", column, ddl)
        # 旧坐标来源不明：显式标记，禁止直接展示
        conn.execute(
            text(
                "UPDATE hospital_branches SET coordinate_system = 'UNKNOWN',"
                " coordinate_source = 'legacy_unverified', coordinate_verified = 0"
                " WHERE coordinate_system = 'UNKNOWN'"
            )
        )
    if has_table(conn, "orders"):
        for column, ddl in ORDER_COLUMNS:
            add_column(conn, "orders", column, ddl)
