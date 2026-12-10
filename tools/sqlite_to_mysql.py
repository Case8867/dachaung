"""把 SQLite 库的数据复制到 MySQL（M7.2.1 存量迁移验证用）。

    python tools/sqlite_to_mysql.py \
      --source sqlite:///D:/Projects/dachuang/backend/app.db \
      --target mysql+pymysql://root:pass@127.0.0.1:3307/ancheng_verify?charset=utf8mb4

只复制"目标模型里存在的列"，缺列用模型默认值填充；外键在导入期间关闭，
导入完成后校验行数与关键金额。目标是**验证工具**，不是生产在线迁移方案。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import MetaData, Table, create_engine, inspect, text  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.core.migrations import apply_pending  # noqa: E402
from app.models import Base  # noqa: E402


def build_engine(url: str):
    kwargs: dict = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url:
            kwargs["poolclass"] = StaticPool
    return create_engine(url, **kwargs)


def coerce(value, column):
    if value is None:
        return None
    type_name = type(column.type).__name__.lower()
    if "json" in type_name:
        if isinstance(value, (dict, list)):
            return value
        if isinstance(value, (str, bytes)):
            try:
                return json.loads(value)
            except (TypeError, ValueError):
                return None
    if "datetime" in type_name and isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    if "date" in type_name and isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    if "bool" in type_name:
        return bool(value)
    return value


def default_for(column):
    if column.nullable:
        return None
    default = column.default
    if default is not None:
        arg = default.arg
        if callable(arg):
            try:
                return arg(None)
            except TypeError:
                return arg()
        return arg
    raise SystemExit(f"目标列 {column.table.name}.{column.name} 不可空且无默认值，无法自动填充")


def table_columns(table: Table) -> list[str]:
    return [column.name for column in table.columns]


def copy_table(source, target, table: Table) -> tuple[int, int]:
    target_names = set(table_columns(table))
    with source.connect() as src:
        source_names = {
            row[1] for row in src.execute(text(f"PRAGMA table_info({table.name})")).fetchall()
        } if source.dialect.name == "sqlite" else {
            column["name"] for column in inspect(source).get_columns(table.name)
        }
        if not source_names:
            return 0, 0
        shared = [name for name in target_names if name in source_names]
        rows = src.execute(text(f"SELECT {', '.join(shared)} FROM {table.name}")).fetchall()

    source_count = len(rows)
    if not rows:
        return 0, source_count

    payload = []
    for row in rows:
        values = dict(zip(shared, row))
        record = {}
        for column in table.columns:
            if column.name in shared:
                record[column.name] = coerce(values[column.name], column)
            else:
                record[column.name] = default_for(column)
        payload.append(record)

    with target.begin() as conn:
        conn.execute(table.insert(), payload)
    return len(payload), source_count


def main() -> int:
    parser = argparse.ArgumentParser(description="SQLite → MySQL 数据复制（验证用）")
    parser.add_argument("--source", required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument("--skip", default="", help="逗号分隔的跳过表")
    args = parser.parse_args()

    source = build_engine(args.source)
    target = build_engine(args.target)
    apply_pending(target)
    Base.metadata.create_all(bind=target)

    skip = {name.strip() for name in args.skip.split(",") if name.strip()}
    source_tables = set(inspect(source).get_table_names())
    copied: dict[str, int] = {}
    failures: list[str] = []

    with target.begin() as conn:
        if target.dialect.name == "mysql":
            conn.execute(text("SET FOREIGN_KEY_CHECKS=0"))
    for table in Base.metadata.sorted_tables:
        if table.name in skip or table.name not in source_tables:
            continue
        if table.name in ("schema_migrations", "migration_failures"):
            continue
        try:
            written, source_count = copy_table(source, target, table)
        except Exception as exc:  # noqa: BLE001
            failures.append(f"{table.name}: {type(exc).__name__}: {exc}")
            continue
        if written != source_count:
            failures.append(f"{table.name}: 行数不一致 {written}/{source_count}")
        if written:
            copied[table.name] = written
    with target.begin() as conn:
        if target.dialect.name == "mysql":
            conn.execute(text("SET FOREIGN_KEY_CHECKS=1"))

    print(json.dumps({"copied": copied}, ensure_ascii=False, indent=2))
    sums = compare_money(source, target)
    print(json.dumps({"moneySums": sums}, ensure_ascii=False, indent=2))
    mismatched = {k: v for k, v in sums.items() if v["source"] != v["target"]}
    if mismatched:
        print(f"金额汇总不一致：{mismatched}", file=sys.stderr)
        return 1
    if failures:
        print("复制失败：", file=sys.stderr)
        for item in failures:
            print("  -", item, file=sys.stderr)
        return 1
    return 0


MONEY_TABLES = {
    "orders": ("amount_cents", "upgrade_amount_cents", "refund_cents"),
    "payment_orders": ("amount_cents",),
    "refunds": ("amount_cents",),
    "provider_settlements": ("gross_cents", "commission_cents", "net_cents"),
}


def compare_money(source, target) -> dict[str, dict[str, int]]:
    """核心金额列求和比对，确认迁移没有丢失或改写金额。"""
    result: dict[str, dict[str, int]] = {}
    for table, columns in MONEY_TABLES.items():
        entry = {"source": 0, "target": 0}
        for column in columns:
            sql = text(f"SELECT COALESCE(SUM({column}), 0) FROM {table}")
            try:
                entry["source"] += int(source.connect().execute(sql).scalar() or 0)
            except Exception:  # noqa: BLE001 - 旧表可能没有该列
                continue
            entry["target"] += int(target.connect().execute(sql).scalar() or 0)
        result[table] = entry
    return result


if __name__ == "__main__":
    raise SystemExit(main())
