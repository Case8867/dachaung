"""结算出款与争议保护：账本状态 ≠ 实际到账。"""

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import digest_token, new_token, utcnow
from app.models import AuditLog, Order, ProviderSettlement, Session as UserSession, User
from datetime import timedelta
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
            ("owner", "usr_settle_owner", "user"),
            ("guide", "usr_settle_guide", "guide", "guide_001"),
        ]
    )
    with SessionLocal() as db:
        tokens["finance"] = _staff(db, "usr_settle_finance", "finance")
    return tokens


def _settlement_id(order_id: str) -> str:
    with SessionLocal() as db:
        return db.query(ProviderSettlement).filter_by(order_id=order_id).one().id


def test_dispute_blocks_payout_and_settlement(client: TestClient, actors: dict):
    order = completed_order(client, actors)
    complaint = client.post(
        f"{BASE}/orders/{order['id']}/complaints",
        json={"complaintType": "fee", "description": "对费用有异议，需要客服核对"},
        headers=auth(actors["owner"]),
    )
    assert complaint.status_code == 200, complaint.text
    settlement_id = _settlement_id(order["id"])

    with SessionLocal() as db:
        assert db.get(Order, order["id"]).settlement_status == "PAUSED_DISPUTE"

    blocked_payout = client.post(
        f"{BASE}/admin/settlements/{settlement_id}/payout",
        json={"payoutRef": "BANK-001", "payoutChannel": "offline"},
        headers=auth(actors["finance"]),
    )
    assert blocked_payout.status_code == 409
    assert "争议" in blocked_payout.json()["message"]

    blocked_status = client.post(
        f"{BASE}/admin/settlements/{settlement_id}/status",
        json={"status": "SETTLED"},
        headers=auth(actors["finance"]),
    )
    assert blocked_status.status_code in (409,)


def test_payout_requires_reference_and_is_audited(client: TestClient, actors: dict):
    order = completed_order(client, actors)
    settlement_id = _settlement_id(order["id"])

    missing = client.post(
        f"{BASE}/admin/settlements/{settlement_id}/payout",
        json={"payoutRef": "  ", "payoutChannel": "offline"},
        headers=auth(actors["finance"]),
    )
    assert missing.status_code == 422

    ok = client.post(
        f"{BASE}/admin/settlements/{settlement_id}/payout",
        json={"payoutRef": "BANK-20261210-9", "payoutChannel": "offline"},
        headers=auth(actors["finance"]),
    )
    assert ok.status_code == 200, ok.text

    again = client.post(
        f"{BASE}/admin/settlements/{settlement_id}/payout",
        json={"payoutRef": "BANK-20261210-9", "payoutChannel": "offline"},
        headers=auth(actors["finance"]),
    )
    assert again.status_code == 409, "重复登记出款必须拒绝"

    with SessionLocal() as db:
        row = db.get(ProviderSettlement, settlement_id)
        assert row.payout_status == "PAID"
        assert row.payout_ref == "BANK-20261210-9"
        assert row.paid_out_at is not None
        logs = (
            db.query(AuditLog)
            .filter_by(action="settlement.payout", resource_id=settlement_id)
            .all()
        )
        assert len(logs) == 1
        assert logs[0].detail["payoutRef"] == "BANK-20261210-9"


def test_settled_requires_payout_registration(client: TestClient, actors: dict):
    order = completed_order(client, actors)
    settlement_id = _settlement_id(order["id"])

    premature = client.post(
        f"{BASE}/admin/settlements/{settlement_id}/status",
        json={"status": "SETTLED"},
        headers=auth(actors["finance"]),
    )
    assert premature.status_code == 409

    client.post(
        f"{BASE}/admin/settlements/{settlement_id}/payout",
        json={"payoutRef": "BANK-20261210-10"},
        headers=auth(actors["finance"]),
    )
    settled = client.post(
        f"{BASE}/admin/settlements/{settlement_id}/status",
        json={"status": "SETTLED"},
        headers=auth(actors["finance"]),
    )
    assert settled.status_code == 200, settled.text
    assert settled.json()["data"]["payoutStatus"] == "PAID"
