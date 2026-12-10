"""迁移兼容性回归：旧目录无损迁移、金额回填、失败记录、重复执行。"""

from datetime import datetime

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

from app.core.migrations import Migration, apply_pending, migration_status
from app.migrations.v0001_catalog_reset import load_departments, reset_legacy_catalog
from app.migrations.v0004_order_trade import backfill_legacy_amounts
from app.models import Base


def memory_engine():
    return create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )


def legacy_catalog_schema(engine) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE hospitals ("
                " id VARCHAR(48) PRIMARY KEY, name VARCHAR(128), city VARCHAR(60),"
                " address VARCHAR(255), departments JSON, notice VARCHAR(255),"
                " distance_text VARCHAR(64), verified BOOLEAN DEFAULT 0, created_at DATETIME)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE doctors (id VARCHAR(48) PRIMARY KEY, hospital_id VARCHAR(48),"
                " name VARCHAR(64), title VARCHAR(64), department VARCHAR(64), created_at DATETIME)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE guide_hospitals (id INTEGER PRIMARY KEY, guide_id VARCHAR(48),"
                " hospital_id VARCHAR(48))"
            )
        )
        conn.execute(
            text(
                "INSERT INTO hospitals (id, name, city, address, departments, notice, verified,"
                " created_at) VALUES (:id, :name, :city, :addr, :depts, :notice, 1, :at)"
            ),
            {
                "id": "hospital_legacy",
                "name": "老医院",
                "city": "宜昌市",
                "addr": "西陵区 1 号",
                "depts": '["内科", "外科", "内科"]',
                "notice": "旧提示",
                "at": datetime(2026, 1, 1),
            },
        )
        conn.execute(
            text(
                "INSERT INTO hospitals (id, name, city, address, departments, verified, created_at)"
                " VALUES ('hospital_unverified', '待核验医院', '宜昌市', '', '[]', 0, :at)"
            ),
            {"at": datetime(2026, 1, 2)},
        )
        conn.execute(
            text(
                "INSERT INTO doctors (id, hospital_id, name, title, department, created_at)"
                " VALUES ('doctor_1', 'hospital_legacy', '张医生', '主任', '内科', :at)"
            ),
            {"at": datetime(2026, 1, 1)},
        )


def test_legacy_catalog_migrates_without_data_loss():
    engine = memory_engine()
    legacy_catalog_schema(engine)
    Base.metadata.create_all(bind=engine)

    with engine.begin() as conn:
        reset_legacy_catalog(conn)

    with engine.begin() as conn:
        hospitals = conn.execute(
            text("SELECT id, name, city, status, source, departments FROM hospitals ORDER BY id")
        ).fetchall()
        doctors = conn.execute(text("SELECT id, name FROM doctors")).fetchall()
        branches = conn.execute(
            text("SELECT id, hospital_id, name FROM hospital_branches ORDER BY id")
        ).fetchall()
        departments = conn.execute(
            text("SELECT name FROM hospital_departments WHERE branch_id = :b ORDER BY name"),
            {"b": "hospital_legacy:main"},
        ).fetchall()

    assert len(hospitals) == 2, "旧医院数据必须保留"
    assert hospitals[0][0] == "hospital_legacy"
    assert hospitals[0][3] == "active"  # verified=1
    assert hospitals[0][4] == "legacy"
    assert hospitals[1][3] == "pending"  # verified=0
    assert hospitals[1][4] == "legacy"
    assert len(doctors) == 1, "doctor 数据不能丢"
    assert branches == [
        ("hospital_legacy:main", "hospital_legacy", "本部"),
        ("hospital_unverified:main", "hospital_unverified", "本部"),
    ]
    assert [row[0] for row in departments] == ["内科", "外科"]

    # 幂等：再跑一次不产生重复院区/科室
    with engine.begin() as conn:
        reset_legacy_catalog(conn)
        assert conn.execute(text("SELECT COUNT(*) FROM hospital_branches")).scalar() == 2
        assert conn.execute(text("SELECT COUNT(*) FROM hospital_departments")).scalar() == 2


def test_departments_parser_handles_legacy_shapes():
    assert load_departments('["内科", {"name": "外科"}]') == ["内科", "外科"]
    assert load_departments([]) == []
    assert load_departments(None) == []
    assert load_departments("not-json") == []
    assert load_departments(b'["\xe5\x84\xbf\xe7\xa7\x91"]') == ["儿科"]


def test_amount_backfill_matches_expected_cents():
    engine = memory_engine()
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE orders (id VARCHAR(48) PRIMARY KEY, budget_min INTEGER,"
                " budget_max INTEGER, amount_cents INTEGER DEFAULT 0)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO orders (id, budget_min, budget_max, amount_cents)"
                " VALUES ('o1', 100, 300, 0), ('o2', 0, 0, 0), ('o3', 50, 150, 9999)"
            )
        )

    with engine.begin() as conn:
        assert backfill_legacy_amounts(conn) == 1

    with engine.begin() as conn:
        rows = dict(
            conn.execute(text("SELECT id, amount_cents FROM orders")).fetchall()
        )
    # (100 + 300) * 50 = 20000 分；已有金额与无预算的不动
    assert rows == {"o1": 20000, "o2": 0, "o3": 9999}


def test_migration_failure_is_recorded_and_retryable():
    engine = memory_engine()

    def broken(conn) -> None:
        conn.execute(text("SELECT * FROM table_that_does_not_exist"))

    failing = [Migration("9999_broken", "故意失败", broken)]
    with pytest.raises(Exception):
        apply_pending(engine, failing)

    status = migration_status(engine)
    assert status["failures"] and status["failures"][0]["migrationId"] == "9999_broken"
    assert "OperationalError" in status["failures"][0]["error"]


def test_migrations_are_idempotent():
    engine = memory_engine()
    Base.metadata.create_all(bind=engine)

    from app import migrations  # noqa: F401  注册全部迁移
    from app.core.migrations import MIGRATIONS

    first = apply_pending(engine)
    assert first, "空库应执行迁移"
    second = apply_pending(engine)
    assert second == [], "重复执行不应再次应用"

    status = migration_status(engine)
    assert status["pending"] == []
    assert len(status["applied"]) == len(MIGRATIONS)
