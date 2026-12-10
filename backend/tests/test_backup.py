"""备份与恢复演练（SQLite 真实执行；MySQL 依赖本机 mysqldump）。"""

import sqlite3
from pathlib import Path

import pytest

from app.core.backup import BackupError, backup_database, restore_database

DRILL_DIR = Path(__file__).resolve().parents[2] / ".pytest-records" / "backup-drill"


def make_sqlite(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE orders (id TEXT PRIMARY KEY, amount_cents INTEGER)")
        conn.execute("CREATE TABLE users (id TEXT PRIMARY KEY, name TEXT)")
        conn.executemany(
            "INSERT INTO orders VALUES (?, ?)",
            [("o1", 19900), ("o2", 39900), ("o3", 0)],
        )
        conn.execute("INSERT INTO users VALUES ('u1', '张三')")
        conn.commit()


def counts(path: Path) -> tuple[int, int]:
    with sqlite3.connect(path) as conn:
        orders = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    return orders, users


def test_sqlite_backup_and_restore_round_trip():
    db_path = DRILL_DIR / "drill.db"
    make_sqlite(db_path)
    before = counts(db_path)

    backup = backup_database(f"sqlite:///{db_path}", DRILL_DIR / "backups", "drill")
    assert backup.exists() and backup.stat().st_size > 0

    # 模拟误操作：删掉订单表
    with sqlite3.connect(db_path) as conn:
        conn.execute("DROP TABLE orders")
        conn.commit()
    with sqlite3.connect(db_path) as conn:
        assert conn.execute(
            "SELECT name FROM sqlite_master WHERE name='orders'"
        ).fetchone() is None

    restore_database(f"sqlite:///{db_path}", backup)
    assert counts(db_path) == before


def test_backup_rejects_memory_database():
    with pytest.raises(BackupError):
        backup_database("sqlite://", DRILL_DIR / "backups")


def test_mysql_backup_requires_dump_client():
    import shutil

    if shutil.which("mysqldump"):
        pytest.skip("本机有 mysqldump，跳过缺少客户端的分支")
    with pytest.raises(BackupError):
        backup_database(
            "mysql+pymysql://root:secret@127.0.0.1:3306/ancheng", DRILL_DIR / "backups"
        )
