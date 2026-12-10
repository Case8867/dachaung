"""备份数据库。

    python scripts/db_backup.py --out backups
    python scripts/db_backup.py --out D:/backups --label before-release

SQLite 复制文件；MySQL 调用 mysqldump（需要本机安装 MySQL 客户端）。
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.backup import BackupError, backup_database  # noqa: E402
from app.core.config import get_settings  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="备份数据库")
    parser.add_argument("--out", default="backups", help="备份目录")
    parser.add_argument("--label", default="", help="文件名后缀标签")
    parser.add_argument("--url", default="", help="覆盖 DATABASE_URL（默认读配置）")
    args = parser.parse_args()

    url = args.url or get_settings().database_url
    try:
        path = backup_database(url, Path(args.out), args.label)
    except BackupError as exc:
        print(f"备份失败：{exc}", file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
