"""完整性检查规则：干净数据通过，坏数据能被发现。"""

from sqlalchemy import text

from app.core.database import SessionLocal
from app.core.integrity import WARNING_CHECKS, run_checks
from tests.support import create_order, make_actors


def test_clean_database_has_no_hard_problems(client):
    with SessionLocal() as db:
        problems = run_checks(db)
    hard = {k: v for k, v in problems.items() if k not in WARNING_CHECKS}
    assert hard == {}, f"干净测试库不应有完整性问题：{hard}"


def test_orphan_and_amount_errors_are_detected(client):
    actors = make_actors([("owner", "usr_integrity_owner", "user")])
    order = create_order(client, actors["owner"])

    with SessionLocal() as db:
        db.execute(
            text(
                "UPDATE orders SET owner_id = 'missing_user', patient_id = 'missing_patient',"
                " amount_cents = -100, payment_status = 'PAID' WHERE id = :id"
            ),
            {"id": order["id"]},
        )
        db.commit()
        problems = run_checks(db)

    assert "orders.owner_missing" in problems
    assert "orders.patient_id_orphan" in problems
    assert "orders.negative_amount" in problems
    assert "orders.paid_without_payment" in problems


def test_settlement_ledger_mismatch_is_detected(client):
    actors = make_actors([("owner", "usr_integrity_settle", "user")])
    order = create_order(client, actors["owner"])

    with SessionLocal() as db:
        db.execute(
            text(
                "INSERT INTO provider_settlements (id, order_id, provider_id, gross_cents,"
                " commission_cents, net_cents, commission_rule_id, status, payout_status,"
                " payout_ref, payout_channel, initiated_at, created_at)"
                " VALUES ('s_bad', :order_id, 'missing_guide', 10000, 1200, 8000, '',"
                " 'SETTLED', 'UNPAID', '', '', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {"order_id": order["id"]},
        )
        db.commit()
        problems = run_checks(db)
        db.execute(text("DELETE FROM provider_settlements WHERE id = 's_bad'"))
        db.commit()

    assert "settlements.gross_mismatch" in problems
    assert "settlements.provider_missing" in problems
    assert "settlements.settled_without_payout" in problems
