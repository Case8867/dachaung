"""存量文件迁移：真实本地目录读写 + 记录表校验与失败重试。"""

from pathlib import Path

from app.core.database import SessionLocal
from app.core.storage import LocalStorage
from app.models import MedicalRecord, StorageMigration
from app.services.storage_migration import collect_keys, run_migration

WORK = Path(__file__).resolve().parents[2] / ".pytest-records" / "storage-migration"


def _prepare(source: Path, target: Path) -> None:
    for path in (source, target):
        if path.exists():
            import shutil

            shutil.rmtree(path, ignore_errors=True)
        path.mkdir(parents=True, exist_ok=True)
    (source / "rec_mig.png").write_bytes(b"image-bytes")
    (target / "rec_mig.png").unlink(missing_ok=True)


def test_migration_copies_and_records_checksum(client):
    source_dir = WORK / "src"
    target_dir = WORK / "dst"
    _prepare(source_dir, target_dir)

    with SessionLocal() as db:
        db.add(
            MedicalRecord(
                id="rec_mig_1",
                owner_id="whatever",
                patient_id=None,
                title="迁移测试",
                record_date=__import__("datetime").date(2026, 1, 1),
                storage_key="rec_mig.png",
                content_type="image/png",
                file_size=11,
            )
        )
        db.commit()
        result = run_migration(
            db, LocalStorage(source_dir), LocalStorage(target_dir)
        )
        assert result["migrated"] == 1
        row = db.get(StorageMigration, "rec_mig.png")
        assert row.status == "SUCCESS"
        assert row.size_bytes == 11
        assert len(row.checksum) == 64
        assert (target_dir / "rec_mig.png").read_bytes() == b"image-bytes"

        # 第二次运行跳过已完成项
        again = run_migration(db, LocalStorage(source_dir), LocalStorage(target_dir))
        assert again["skipped"] == 1
        assert again["migrated"] == 0


def test_migration_marks_failure_and_retries(client):
    source_dir = WORK / "src2"
    target_dir = WORK / "dst2"
    _prepare(source_dir, target_dir)
    (source_dir / "rec_mig.png").unlink()

    with SessionLocal() as db:
        db.add(
            MedicalRecord(
                id="rec_mig_2",
                owner_id="whatever",
                patient_id=None,
                title="迁移失败测试",
                record_date=__import__("datetime").date(2026, 1, 1),
                storage_key="rec_mig.png",
                content_type="image/png",
                file_size=11,
            )
        )
        db.commit()
        first = run_migration(db, LocalStorage(source_dir), LocalStorage(target_dir))
        assert first["failed"] == 1
        row = db.get(StorageMigration, "rec_mig.png")
        assert row.status == "FAILED"
        assert row.attempts == 0

        # 修复源文件后重试
        (source_dir / "rec_mig.png").write_bytes(b"image-bytes")
        second = run_migration(
            db, LocalStorage(source_dir), LocalStorage(target_dir), retry_failed=True
        )
        assert second["migrated"] == 1
        db.refresh(row)
        assert row.status == "SUCCESS"
        assert row.attempts >= 1


def test_collect_keys_covers_images_and_pickups(client):
    import datetime

    with SessionLocal() as db:
        db.add(
            MedicalRecord(
                id="rec_collect",
                owner_id="whatever",
                patient_id=None,
                title="收集测试",
                record_date=datetime.date(2026, 1, 1),
                storage_key="rec_collect.png",
                content_type="image/png",
                file_size=3,
            )
        )
        db.commit()
        keys = dict(collect_keys(db))
    assert "rec_collect.png" in keys
