"""数据库备份与恢复（SQLite 文件复制 / MySQL mysqldump）。

设计目标：
- 迁移前能一键备份，失败可回滚；
- SQLite 与 MySQL 用同一套命令；
- 不把密码写进命令行（通过 `MYSQL_PWD` 环境变量传给客户端）。
"""

from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from sqlalchemy.engine import make_url


class BackupError(RuntimeError):
    pass


def _sqlite_path(url: str) -> Path:
    parsed = make_url(url)
    if parsed.database in (None, "", ":memory:"):
        raise BackupError("内存数据库无法备份")
    path = Path(parsed.database)
    if not path.is_absolute():
        path = Path.cwd() / path
    return path


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def backup_database(url: str, out_dir: Path, label: str = "") -> Path:
    """备份数据库，返回备份文件路径。SQLite 直接复制，MySQL 调 mysqldump。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = f"-{label}" if label else ""
    if url.startswith("sqlite"):
        source = _sqlite_path(url)
        if not source.exists():
            raise BackupError(f"SQLite 文件不存在：{source}")
        target = out_dir / f"{source.stem}-{_timestamp()}{suffix}.db"
        shutil.copy2(source, target)
        return target

    if url.startswith("mysql"):
        parsed = make_url(url)
        dump = shutil.which("mysqldump")
        if dump is None:
            raise BackupError("未找到 mysqldump，请在安装 MySQL 客户端后再备份")
        target = out_dir / f"{parsed.database}-{_timestamp()}{suffix}.sql"
        env = dict(os.environ)
        if parsed.password:
            env["MYSQL_PWD"] = parsed.password
        command = [
            dump,
            f"--host={parsed.host or '127.0.0.1'}",
            f"--port={parsed.port or 3306}",
            f"--user={parsed.username or 'root'}",
            "--single-transaction",
            "--routines",
            "--triggers",
            "--default-character-set=utf8mb4",
            parsed.database or "",
        ]
        with target.open("wb") as handle:
            result = subprocess.run(command, stdout=handle, stderr=subprocess.PIPE, env=env)
        if result.returncode != 0:
            target.unlink(missing_ok=True)
            raise BackupError(
                "mysqldump 失败：" + result.stderr.decode("utf-8", errors="ignore")[:500]
            )
        return target

    raise BackupError(f"不支持的数据库类型：{url.split(':', 1)[0]}")


def restore_database(url: str, source: Path) -> None:
    """从备份恢复。调用方必须先确认已停止写入。"""
    if not source.exists():
        raise BackupError(f"备份文件不存在：{source}")
    if url.startswith("sqlite"):
        target = _sqlite_path(url)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        return

    if url.startswith("mysql"):
        parsed = make_url(url)
        client = shutil.which("mysql")
        if client is None:
            raise BackupError("未找到 mysql 客户端，无法恢复")
        env = dict(os.environ)
        if parsed.password:
            env["MYSQL_PWD"] = parsed.password
        command = [
            client,
            f"--host={parsed.host or '127.0.0.1'}",
            f"--port={parsed.port or 3306}",
            f"--user={parsed.username or 'root'}",
            "--default-character-set=utf8mb4",
            parsed.database or "",
        ]
        with source.open("rb") as handle:
            result = subprocess.run(command, stdin=handle, stderr=subprocess.PIPE, env=env)
        if result.returncode != 0:
            raise BackupError(
                "mysql 恢复失败：" + result.stderr.decode("utf-8", errors="ignore")[:500]
            )
        return

    raise BackupError(f"不支持的数据库类型：{url.split(':', 1)[0]}")
