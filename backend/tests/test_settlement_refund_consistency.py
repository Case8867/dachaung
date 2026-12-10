"""M7.2.5-D：退款、结算与争议的金额/状态一致性。"""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import digest_token, new_token, utcnow
from app.models import Order, ProviderSettlement, Session as UserSession, User
from tests.support import BASE, auth, completed_order, make_actors


def _staff(db, user_id: str, role: str) -> str:
    user = User(id=user_id, name="员工" + role, role="user", staff_role=role)
    db.add(user)
    db.flush()
    token = new_token()
    db.add(
        UserSession(
            token_digest=digest_token(token),
            user_id=user.id,
            expires_at=utcnow() + timedelta(hours=2),
        )
    )
    db.commit()
    return token


@pytest.fixture
def actors() -> dict:
    tokens = make_actors(
        [
            ("owner", "usr_d_owner", "user"),
            ("guide", "usr_d_guide", "guide", "guide_001"),
        ]
    )
    with SessionLocal() as db:
        tokens["finance"] = _staff(db, "usr_d_finance", "finance")
        tokens["support"] = _staff(db, "usr_d_support", "support")
    return tokens


def _settlement(order_id: str) -> ProviderSettlement:
    with SessionLocal() as db:
        return db.query(ProviderSettlement).filter_by(order_id=order_id).one()


def _refund(client, actors, order_id: str, amount: int):
    return client.post(
        f"{BASE}/admin/orders/{order_id}/refunds",
        json={"amountCents": amount, "reason": "服务补偿测试"},
        headers=auth(actors["finance"]),
    )


def test_partial_refund_recomputes_settlement_and_keeps_settleable(
    client: TestClient, actors: dict
):
    order = completed_order(client, actors)
    before = _settlement(order["id"])
    assert before.gross_cents == 19900

    resp = _refund(client, actors, order["id"], 10000)
    assert resp.status_code == 200, resp.text

    detail = client.get(f"{BASE}/orders/{order['id']}", headers=auth(actors["owner"])).json()["data"]
    assert detail["paymentStatus"] == "PARTIALLY_REFUNDED"

    after = _settlement(order["id"])
    # 19900 - 10000 = 9900；抽成 12% = 1188；净额 8712
    assert after.gross_cents == 9900
    assert after.commission_cents == 1188
    assert after.net_cents == 8712
    assert after.refunded_cents == 10000
    assert after.status == "INITIATED"
    with SessionLocal() as db:
        assert db.get(Order, order["id"]).settlement_status == "SETTLEMENT_INITIATED"


def test_full_refund_cancels_settlement(client: TestClient, actors: dict):
    order = completed_order(client, actors)
    resp = _refund(client, actors, order["id"], 19900)
    assert resp.status_code == 200, resp.text

    after = _settlement(order["id"])
    assert after.gross_cents == 0
    assert after.net_cents == 0
    assert after.status == "CANCELLED"
    with SessionLocal() as db:
        assert db.get(Order, order["id"]).settlement_status == "CANCELLED"


def test_over_refund_is_rejected(client: TestClient, actors: dict):
    order = completed_order(client, actors)
    first = _refund(client, actors, order["id"], 15000)
    assert first.status_code == 200
    second = _refund(client, actors, order["id"], 6000)
    assert second.status_code == 422, second.text


def test_refund_after_payout_flags_finance_anomaly(client: TestClient, actors: dict):
    order = completed_order(client, actors)
    settlement = _settlement(order["id"])
    paid = client.post(
        f"{BASE}/admin/settlements/{settlement.id}/payout",
        json={"payoutRef": "BANK-D-001", "payoutChannel": "offline"},
        headers=auth(actors["finance"]),
    )
    assert paid.status_code == 200, paid.text

    refunded = _refund(client, actors, order["id"], 5000)
    assert refunded.status_code == 200, refunded.text

    with SessionLocal() as db:
        row = db.get(ProviderSettlement, settlement.id)
        assert row.status == "REFUND_AFTER_PAYOUT"
        assert db.get(Order, order["id"]).settlement_status == "REFUND_AFTER_PAYOUT"

    # 不能再标记已结算
    blocked = client.post(
        f"{BASE}/admin/settlements/{settlement.id}/status",
        json={"status": "SETTLED"},
        headers=auth(actors["finance"]),
    )
    assert blocked.status_code == 409


def test_dispute_pauses_then_resume_restores_settlement(client: TestClient, actors: dict):
    order = completed_order(client, actors)
    settlement = _settlement(order["id"])

    complaint = client.post(
        f"{BASE}/orders/{order['id']}/complaints",
        json={"complaintType": "fee", "description": "对费用有异议需要核对"},
        headers=auth(actors["owner"]),
    )
    assert complaint.status_code == 200, complaint.text
    with SessionLocal() as db:
        assert db.get(ProviderSettlement, settlement.id).status == "PAUSED_DISPUTE"

    resolved = client.post(
        f"{BASE}/admin/complaints/{complaint.json()['data']['id']}/resolve",
        json={"status": "rejected", "result": "费用无误，投诉不成立", "orderOutcome": "resume"},
        headers=auth(actors["support"]),
    )
    assert resolved.status_code == 200, resolved.text
    with SessionLocal() as db:
        row = db.get(ProviderSettlement, settlement.id)
        assert row.status == "INITIATED"
        order_row = db.get(Order, order["id"])
        assert order_row.status == "COMPLETED"
        assert order_row.settlement_status == "SETTLEMENT_INITIATED"


def test_dispute_cancel_cancels_settlement_after_refund(client: TestClient, actors: dict):
    order = completed_order(client, actors)
    settlement = _settlement(order["id"])
    complaint = client.post(
        f"{BASE}/orders/{order['id']}/complaints",
        json={"complaintType": "service_quality", "description": "服务严重不符要求退款"},
        headers=auth(actors["owner"]),
    )
    assert complaint.status_code == 200

    # 未退款前不能直接以取消结案
    blocked = client.post(
        f"{BASE}/admin/complaints/{complaint.json()['data']['id']}/resolve",
        json={"status": "resolved", "result": "同意退款并结案", "orderOutcome": "cancel"},
        headers=auth(actors["support"]),
    )
    assert blocked.status_code == 409

    refunded = _refund(client, actors, order["id"], 19900)
    assert refunded.status_code == 200, refunded.text

    resolved = client.post(
        f"{BASE}/admin/complaints/{complaint.json()['data']['id']}/resolve",
        json={"status": "resolved", "result": "已全额退款并结案", "orderOutcome": "cancel"},
        headers=auth(actors["support"]),
    )
    assert resolved.status_code == 200, resolved.text
    with SessionLocal() as db:
        assert db.get(Order, order["id"]).status == "CANCELLED"
        assert db.get(ProviderSettlement, settlement.id).status == "CANCELLED"
