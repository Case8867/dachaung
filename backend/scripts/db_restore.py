"""从备份恢复数据库（会覆盖当前库，必须显式确认）。

    python scripts/db_restore.py --file backups/app-20261210-120000.db --yes

恢复前请停止 API 与 jobs 进程；恢复后跑一次 `scripts/db_migrate.py status` 确认版本。
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.backup import BackupError, restore_database  # noqa: E402
from app.core.config import get_settings  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="从备份恢复数据库")
    parser.add_argument("--file", required=True, help="备份文件")
    parser.add_argument("--yes", action="store_true", help="确认覆盖当前数据库")
    parser.add_argument("--url", default="", help="覆盖 DATABASE_URL（默认读配置）")
    args = parser.parse_args()

    if not args.yes:
        print("拒绝执行：恢复会覆盖当前数据库，请加 --yes", file=sys.stderr)
        return 2

    url = args.url or get_settings().database_url
    try:
        restore_database(url, Path(args.file))
    except BackupError as exc:
        print(f"恢复失败：{exc}", file=sys.stderr)
        return 1
    print(f"已从 {args.file} 恢复")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
