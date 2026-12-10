"""存量病历/凭证文件迁移（本地 → S3 兼容存储）。

    python tools/migrate_records_storage.py \\
      --source-dir backend/data/records \\
      --target s3 --bucket ancheng-records --endpoint https://cos... --dry-run

规则：
- 只复制、**不删除原文件**；
- 逐个校验 SHA-256，失败写 `storage_migrations` 并计次，可重复执行重试；
- `--dry-run` 只报告将要迁移的 key；
- 测试/本地可用 `--target local --target-dir <dir>`。

迁移完成后先切换 `STORAGE_BACKEND=s3` 验证读取，再考虑清理本地文件。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import select  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.core.security import utcnow  # noqa: E402
from app.core.storage import LocalStorage, S3Storage, StorageError  # noqa: E402
from app.models import MedicalRecord, OrderPickupLog, RecordImage, StorageMigration  # noqa: E402


def collect_keys(db) -> list[tuple[str, str]]:
    """返回 [(storage_key, content_type)]，覆盖病历、批次照片、取药凭证。"""
    result: dict[str, str] = {}
    for row in db.scalars(select(MedicalRecord)).all():
        if row.storage_key and row.content_type:
            result[row.storage_key] = row.content_type
    for row in db.scalars(select(RecordImage)).all():
        if row.object_key:
            result[row.object_key] = row.content_type or "image/jpeg"
    for row in db.scalars(select(OrderPickupLog)).all():
        if row.receipt_object_key:
            result[row.receipt_object_key] = row.receipt_content_type or "image/jpeg"
    return sorted(result.items())


def build_target(args):
    if args.target == "s3":
        import boto3

        client = boto3.client(
            "s3",
            endpoint_url=args.endpoint or None,
            region_name=args.region or None,
            aws_access_key_id=args.access_key or None,
            aws_secret_access_key=args.secret_key or None,
        )
        storage = S3Storage(client=client)
        # S3Storage 的 bucket 来自 Settings，这里显式覆盖
        storage.bucket = args.bucket
        return storage
    return LocalStorage(Path(args.target_dir))


def main() -> int:
    parser = argparse.ArgumentParser(description="迁移病历/凭证到对象存储")
    parser.add_argument("--source-dir", required=True)
    parser.add_argument("--target", choices=("s3", "local"), default="s3")
    parser.add_argument("--target-dir", default="")
    parser.add_argument("--bucket", default="")
    parser.add_argument("--endpoint", default="")
    parser.add_argument("--region", default="")
    parser.add_argument("--access-key", default="")
    parser.add_argument("--secret-key", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--retry-failed", action="store_true")
    args = parser.parse_args()

    source = LocalStorage(Path(args.source_dir))
    target = build_target(args)
    moved = skipped = failed = 0

    with SessionLocal() as db:
        keys = collect_keys(db)
        if args.limit:
            keys = keys[: args.limit]
        for key, content_type in keys:
            record = db.get(StorageMigration, key)
            if record and record.status == "SUCCESS" and not args.retry_failed:
                skipped += 1
                continue
            if args.dry_run:
                print(json.dumps({"dryRun": key}, ensure_ascii=False))
                continue
            try:
                data = source.get(key)
            except StorageError as exc:
                failed += 1
                _mark(db, record, key, "FAILED", str(exc))
                continue
            checksum = hashlib.sha256(data).hexdigest()
            attempt = (record.attempts if record else 0) + 1
            try:
                target.put(key, data, content_type)
                if not target.exists(key) or target.get(key) != data:
                    raise StorageError("校验失败：目标文件内容不一致")
            except Exception as exc:  # noqa: BLE001
                failed += 1
                _mark(db, record, key, "FAILED", f"{type(exc).__name__}: {exc}", attempt)
                continue
            _mark(db, record, key, "SUCCESS", "", attempt, len(data), checksum)
            moved += 1
        db.commit()

    print(
        json.dumps(
            {"migrated": moved, "skipped": skipped, "failed": failed}, ensure_ascii=False
        )
    )
    return 1 if failed else 0


def _mark(
    db,
    record,
    key: str,
    status: str,
    error: str = "",
    attempts: int = 0,
    size: int = 0,
    checksum: str = "",
) -> None:
    if record is None:
        record = StorageMigration(storage_key=key)
        db.add(record)
    record.status = status
    record.error = error[:500]
    record.attempts = max(record.attempts or 0, attempts)
    if status == "SUCCESS":
        record.size_bytes = size
        record.checksum = checksum
        record.migrated_at = utcnow()
    db.flush()


if __name__ == "__main__":
    raise SystemExit(main())
