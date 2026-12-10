"""健康档案字段与批次/图片/识别表（M4）。

`medical_records` 新增确认状态与元信息；批次上传三张表由 create_all 建出。
历史资料统一标记为 `USER_CONFIRMED`（此前上传即归本人所有，视为已确认）。
"""

from sqlalchemy import text

from app.core.migrations import add_column, has_table, migration

RECORD_COLUMNS = (
    ("upload_batch_id", "VARCHAR(48) NULL"),
    ("hospital_branch_id", "VARCHAR(48) NOT NULL DEFAULT ''"),
    ("department", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ("record_type", "VARCHAR(32) NOT NULL DEFAULT 'other'"),
    ("source_type", "VARCHAR(32) NOT NULL DEFAULT 'USER_UPLOAD'"),
    ("verification_status", "VARCHAR(32) NOT NULL DEFAULT 'USER_CONFIRMED'"),
    ("uploader_id", "VARCHAR(48) NOT NULL DEFAULT ''"),
    ("confirmed_by", "VARCHAR(48) NOT NULL DEFAULT ''"),
    ("confirmed_at", "DATETIME NULL"),
    ("version", "INTEGER NOT NULL DEFAULT 1"),
    ("visit_date_provided", "BOOLEAN NOT NULL DEFAULT 0"),
)


@migration("0006_health_records", "健康档案批次与确认状态字段")
def add_health_record_columns(conn) -> None:
    if not has_table(conn, "medical_records"):
        return
    for column, ddl in RECORD_COLUMNS:
        add_column(conn, "medical_records", column, ddl)
    # 历史资料都是用户手填日期后上传的，视为已提供
    conn.execute(
        text("UPDATE medical_records SET visit_date_provided = 1 WHERE visit_date_provided = 0")
    )
    conn.execute(
        text(
            "UPDATE medical_records SET confirmed_by = owner_id,"
            " confirmed_at = created_at"
            " WHERE confirmed_by = '' AND verification_status = 'USER_CONFIRMED'"
        )
    )
