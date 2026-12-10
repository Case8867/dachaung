"""数据库迁移命令（生产发布流程使用）。

    python scripts/db_migrate.py status
    python scripts/db_migrate.py upgrade --backup
    python scripts/db_migrate.py upgrade --backup --backup-dir D:/backups

约定：
- 生产服务启动**不再**自动建表/迁移（`app_env=production` 时跳过）；
- 迁移前可用 `--backup` 生成备份；失败会写 `migration_failures` 并打印备份路径；
- `--no-create-tables` 只跑迁移，不补建缺失表（通常不需要）。
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.backup import BackupError, backup_database  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.database import engine  # noqa: E402
from app.core.migrations import apply_pending, migration_status  # noqa: E402
from app import migrations  # noqa: E402,F401  导入即注册迁移


def cmd_status(_: argparse.Namespace) -> int:
    print(json.dumps(migration_status(engine), indent=2, ensure_ascii=False))
    return 0


def cmd_upgrade(args: argparse.Namespace) -> int:
    settings = get_settings()
    backup_path = None
    if args.backup:
        try:
            backup_path = backup_database(
                settings.database_url, Path(args.backup_dir), label="pre-migrate"
            )
        except BackupError as exc:
            print(f"备份失败，已中止迁移：{exc}", file=sys.stderr)
            return 2
        print(f"已备份到：{backup_path}")

    from app.models import Base

    # 先补建缺失的新表（v0001 改为无损兼容后不再删表，先建表是安全的），
    # 再执行迁移：这样 0003 的回填在旧库上才有 patient_profiles 可用。
    if not args.no_create_tables:
        Base.metadata.create_all(bind=engine)
    try:
        applied = apply_pending(engine)
    except Exception as exc:  # noqa: BLE001
        print(f"迁移失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        if backup_path:
            print(f"可使用备份回滚：{backup_path}", file=sys.stderr)
        return 1

    if not args.no_create_tables:
        Base.metadata.create_all(bind=engine)
    print(json.dumps({"applied": applied}, ensure_ascii=False))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="安程医伴数据库迁移")
    sub = parser.add_subparsers(dest="command", required=True)

    status = sub.add_parser("status", help="查看已应用/待执行迁移与失败记录")
    status.set_defaults(func=cmd_status)

    upgrade = sub.add_parser("upgrade", help="执行待迁移")
    upgrade.add_argument("--backup", action="store_true", help="迁移前备份")
    upgrade.add_argument("--backup-dir", default="backups", help="备份目录")
    upgrade.add_argument("--no-create-tables", action="store_true", help="不补建缺失表")
    upgrade.set_defaults(func=cmd_upgrade)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
