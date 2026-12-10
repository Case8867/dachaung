"""存量文件迁移服务（本地 → 对象存储），供 CLI 与测试调用。"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.core.storage import Storage, StorageError
from app.models import MedicalRecord, OrderPickupLog, RecordImage, StorageMigration


def collect_keys(db: Session) -> list[tuple[str, str]]:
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


def _mark(
    db: Session,
    record: StorageMigration | None,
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


def run_migration(
    db: Session,
    source: Storage,
    target: Storage,
    keys: Iterable[tuple[str, str]] | None = None,
    *,
    dry_run: bool = False,
    limit: int = 0,
    retry_failed: bool = False,
) -> dict[str, int]:
    items = list(keys) if keys is not None else collect_keys(db)
    if limit:
        items = items[:limit]
    moved = skipped = failed = 0
    for key, content_type in items:
        record = db.get(StorageMigration, key)
        if record and record.status == "SUCCESS" and not retry_failed:
            skipped += 1
            continue
        if dry_run:
            continue
        try:
            data = source.get(key)
        except StorageError as exc:
            failed += 1
            _mark(db, record, key, "FAILED", f"{type(exc).__name__}: {exc}")
            continue
        checksum = hashlib.sha256(data).hexdigest()
        attempt = (record.attempts if record else 0) + 1
        try:
            target.put(key, data, content_type)
            if target.get(key) != data:
                raise StorageError("校验失败：目标文件内容不一致")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            _mark(db, record, key, "FAILED", f"{type(exc).__name__}: {exc}", attempt)
            continue
        _mark(db, record, key, "SUCCESS", "", attempt, len(data), checksum)
        moved += 1
    db.commit()
    return {"migrated": moved, "skipped": skipped, "failed": failed}
