"""M6+：管理端补充表 + 新表补齐（生产环境 AUTO_CREATE_TABLES=false 时也能建表）。

此前 0004–0006 的迁移只做补列，新增表依赖 `create_all`。生产环境关闭自动建表后
会缺表，因此这里用 `create_all(checkfirst=True)` 把当前模型里缺失的表一次性补齐，
可重复执行。建表后再补一次旧目录的科室回填（0001 执行时新表可能还不存在）。
"""

from app.core.migrations import migration


@migration("0008_admin_console_tables", "补齐 M1–M6 新增表（幂等 create_all）")
def ensure_all_tables(conn) -> None:
    from app.models import Base

    Base.metadata.create_all(bind=conn)

    from app.migrations.v0001_catalog_reset import backfill_departments

    backfill_departments(conn)
