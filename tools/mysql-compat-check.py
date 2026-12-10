"""MySQL 兼容性静态检查（M7 阶段一使用）。

不是替代真实 MySQL 跑迁移，而是把"能静态证明的问题"先找出来：

1. 用 MySQL 方言编译全部模型的 CREATE TABLE / CREATE INDEX，暴露不支持的列类型；
2. 按 InnoDB + utf8mb4 计算索引前缀字节数，标出超过 3072 字节的索引；
3. 扫描迁移文件里的 SQLite 专属语法（CAST AS INTEGER、PRAGMA、INSERT OR 等）。

用法：
    backend/.venv/Scripts/python.exe tools/mysql-compat-check.py
退出码 1 表示存在硬错误（必然导致 MySQL 迁移失败）。
"""

from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy.dialects import mysql  # noqa: E402
from sqlalchemy.schema import CreateIndex, CreateTable  # noqa: E402

from app.models import Base  # noqa: E402

INDEX_BYTE_LIMIT = 3072  # InnoDB DYNAMIC + utf8mb4
BYTES_PER_CHAR = 4

MIGRATION_PATTERNS = (
    (re.compile(r"CAST\s*\(.*?AS\s+INTEGER", re.I | re.S), "MySQL 的 CAST 不支持 AS INTEGER，应改 SIGNED"),
    (re.compile(r"\bPRAGMA\b", re.I), "PRAGMA 是 SQLite 专属语法"),
    (re.compile(r"INSERT\s+OR\s+(IGNORE|REPLACE)", re.I), "INSERT OR ... 是 SQLite 语法"),
    (re.compile(r"\bAUTOINCREMENT\b", re.I), "AUTOINCREMENT 是 SQLite 语法"),
    (re.compile(r"(?<!\.)\bstrftime\s*\(", re.I), "strftime 是 SQLite 函数（Python 的 .strftime 不算）"),
    (re.compile(r"ON\s+CONFLICT", re.I), "ON CONFLICT 在 MySQL 5.7 不支持"),
    (re.compile(r"DROP\s+TABLE\s+", re.I), "DROP TABLE 需要确认外键处理与生产数据影响"),
)


def index_bytes(column) -> int:
    length = getattr(column.type, "length", None)
    if length is None:
        # 没有长度约束的文本列不参与索引；这里按 255 估算并标注
        length = 255
    return length * BYTES_PER_CHAR


def strip_docstrings(source: str) -> str:
    """去掉模块/函数文档字符串，避免把说明文字里的 SQL 当成真实语句。"""
    return re.sub(r'(""".*?"""|\'\'\'.*?\'\'\')', "", source, flags=re.S)


def main() -> int:
    errors: list[str] = []
    warnings: list[str] = []

    dialect = mysql.dialect()
    for table in Base.metadata.sorted_tables:
        try:
            str(CreateTable(table).compile(dialect=dialect))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{table.name}: CREATE TABLE 无法用 MySQL 方言编译：{exc}")
            continue
        for index in table.indexes:
            try:
                str(CreateIndex(index).compile(dialect=dialect))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{table.name}.{index.name}: CREATE INDEX 编译失败：{exc}")
        keyed = [table.primary_key]
        keyed += [c for c in table.constraints if c.__class__.__name__ == "UniqueConstraint"]
        keyed += list(table.indexes)
        for item in keyed:
            columns = list(getattr(item, "columns", []))
            if not columns:
                continue
            total = sum(index_bytes(col) for col in columns)
            name = getattr(item, "name", None) or "primary-key"
            if total > INDEX_BYTE_LIMIT:
                errors.append(
                    f"{table.name}.{name}: 索引键约 {total} 字节，超过 InnoDB 上限 {INDEX_BYTE_LIMIT}"
                )
            elif total > INDEX_BYTE_LIMIT * 0.8:
                warnings.append(f"{table.name}.{name}: 索引键约 {total} 字节，接近上限")

    migrations = sorted((ROOT / "backend" / "app" / "migrations").glob("v*.py"))
    for path in migrations:
        text = strip_docstrings(path.read_text(encoding="utf-8"))
        for pattern, message in MIGRATION_PATTERNS:
            for match in pattern.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                entry = f"{path.name}:{line}: {message}（{match.group(0)[:60]}）"
                if pattern.pattern.startswith("DROP"):
                    warnings.append(entry)
                else:
                    errors.append(entry)

    print(f"模型表数：{len(Base.metadata.sorted_tables)}；迁移文件数：{len(migrations)}")
    if warnings:
        print("\n警告：")
        for item in warnings:
            print("  -", item)
    if errors:
        print("\n错误：")
        for item in errors:
            print("  -", item)
        print(f"\n结论：发现 {len(errors)} 个硬错误，MySQL 迁移无法直接通过。")
        return 1
    print("\n结论：未发现硬错误（仍需在真实 MySQL 上跑迁移与并发验证）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
