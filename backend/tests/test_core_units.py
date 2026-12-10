import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool

from app.core import states
from app.core.migrations import Migration, add_column, applied_ids, apply_pending, has_column, pending_ids
from app.core.money import cents_to_yuan, require_positive_cents, yuan_to_cents
from app.core.responses import ApiError
from app.core.timeutil import parse_local_date, parse_local_datetime, require_future, today_local


def test_money_uses_integer_cents():
    assert yuan_to_cents(200) == 20000
    assert yuan_to_cents("199.99") == 19999
    assert yuan_to_cents("0.015") == 2
    assert cents_to_yuan(19999) == "199.99"
    assert cents_to_yuan(0) == "0.00"
    with pytest.raises(ApiError):
        yuan_to_cents("abc")
    with pytest.raises(ApiError):
        require_positive_cents(0)
    assert require_positive_cents(1) == 1


def test_state_machine_matches_manual():
    assert set(states.ORDER_TRANSITIONS) == set(states.ORDER_STATES)
    assert states.can_transition(states.ORDER_WAIT_PROVIDER, states.ORDER_WAIT_PAYMENT)
    assert states.can_transition(states.ORDER_WAIT_PAYMENT, states.ORDER_WAIT_SERVICE)
    assert states.can_transition(states.ORDER_IN_SERVICE, states.ORDER_PENDING_CONFIRM)
    assert states.can_transition(states.ORDER_PENDING_CONFIRM, states.ORDER_COMPLETED)
    assert states.can_transition(states.ORDER_AFTERSALE, states.ORDER_COMPLETED)
    assert not states.can_transition(states.ORDER_COMPLETED, states.ORDER_WAIT_SERVICE)
    assert not states.can_transition(states.ORDER_WAIT_PROVIDER, states.ORDER_COMPLETED)
    assert not states.can_transition(states.ORDER_WAIT_PROVIDER, states.ORDER_WAIT_PROVIDER)
    assert states.normalize_legacy_status("pending") == states.ORDER_WAIT_PROVIDER
    assert states.normalize_legacy_status("serving") == states.ORDER_IN_SERVICE
    assert states.ORDER_TERMINAL_STATES == {states.ORDER_COMPLETED, states.ORDER_CANCELLED}


def test_unconfirmed_verification_states_are_excluded_from_analysis():
    assert states.VERIFICATION_USER_CONFIRMED not in states.UNVERIFIED_STATES
    assert states.VERIFICATION_CONFIRMED_INSTRUCTION not in states.UNVERIFIED_STATES
    assert states.VERIFICATION_AI_PENDING in states.UNVERIFIED_STATES
    assert states.VERIFICATION_PROVIDER_PENDING in states.UNVERIFIED_STATES


def test_local_time_is_converted_to_utc():
    assert parse_local_datetime("2026-12-08 09:00").isoformat() == "2026-12-08T01:00:00"
    assert parse_local_date("2026-10-21").isoformat() == "2026-10-21"
    with pytest.raises(ApiError):
        parse_local_datetime("2026/12/08 09:00")
    with pytest.raises(ApiError):
        require_future(parse_local_datetime("2020-01-01 09:00"))
    assert today_local().year >= 2026


@pytest.fixture
def temp_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE demo (id INTEGER PRIMARY KEY)"))
    yield engine
    engine.dispose()


def test_migrations_are_ordered_idempotent_and_recorded(temp_engine):
    def first(conn):
        assert add_column(conn, "demo", "note", "VARCHAR(32) NULL") is True
        assert add_column(conn, "demo", "note", "VARCHAR(32) NULL") is False

    def second(conn):
        add_column(conn, "demo", "amount_cents", "INTEGER NULL")

    ordered = [
        Migration("0001_demo_note", "加 note 列", first),
        Migration("0002_demo_amount", "加 amount 列", second),
    ]

    assert pending_ids(temp_engine, ordered) == ["0001_demo_note", "0002_demo_amount"]
    assert apply_pending(temp_engine, ordered) == ["0001_demo_note", "0002_demo_amount"]

    columns = {col["name"] for col in inspect(temp_engine).get_columns("demo")}
    assert {"note", "amount_cents"} <= columns
    with temp_engine.connect() as conn:
        assert has_column(conn, "demo", "note") is True
    assert pending_ids(temp_engine, ordered) == []
    assert apply_pending(temp_engine, ordered) == []

    with temp_engine.begin() as conn:
        assert applied_ids(conn) == {"0001_demo_note", "0002_demo_amount"}


def test_migration_tolerates_columns_created_by_create_all(temp_engine):
    """新库由 create_all 建出最新结构，补列迁移必须安全跳过而不是失败。"""

    def add_note(conn):
        add_column(conn, "demo", "note", "VARCHAR(32) NULL")

    with temp_engine.begin() as conn:
        conn.execute(text("ALTER TABLE demo ADD COLUMN note VARCHAR(32) NULL"))

    assert apply_pending(temp_engine, [Migration("0001_demo_note", "加 note 列", add_note)]) == [
        "0001_demo_note"
    ]
