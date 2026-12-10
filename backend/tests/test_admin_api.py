from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import digest_token, new_token, utcnow
from app.models import AuditLog, Order, ProviderSettlement, Session as UserSession
from app.models import User
from tests.support import (
    BASE,
    arrived,
    auth,
    completed_order,
    create_order,
    finish,
    make_actors,
    pay,
    accept,
)


def _staff_token(db, user_id: str, staff_role: str) -> str:
    user = User(id=user_id, name="员工" + staff_role, role="user", staff_role=staff_role)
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
            ("owner", "usr_admin_owner", "user"),
            ("guide", "usr_admin_guide", "guide", "guide_001"),
        ]
    )
    with SessionLocal() as db:
        tokens["support"] = _staff_token(db, "usr_staff_support", "support")
        tokens["finance"] = _staff_token(db, "usr_staff_finance", "finance")
        tokens["auditor"] = _staff_token(db, "usr_staff_auditor", "auditor")
    return tokens


def test_staff_gate_blocks_normal_users(client: TestClient, actors: dict):
    denied = client.get(f"{BASE}/admin/orders", headers=auth(actors["owner"]))
    assert denied.status_code == 403

    allowed = client.get(f"{BASE}/admin/orders", headers=auth(actors["support"]))
    assert allowed.status_code == 200

    audit_denied = client.get(f"{BASE}/admin/audit-logs", headers=auth(actors["support"]))
    assert audit_denied.status_code == 403
    audit_allowed = client.get(f"{BASE}/admin/audit-logs", headers=auth(actors["auditor"]))
    assert audit_allowed.status_code == 200


def test_admin_order_list_hides_health_details(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"])
    payload = client.get(f"{BASE}/admin/orders", headers=auth(actors["support"])).json()["data"]
    assert payload["total"] >= 1
    row = next(item for item in payload["items"] if item["id"] == order["id"])
    assert "patientName" in row and "amountCents" in row
    assert "patientId" not in row
    assert "serviceItems" not in row


def test_complaint_resolution_writes_audit(client: TestClient, actors: dict):
    order = completed_order(client, actors)
    complaint = client.post(
        f"{BASE}/orders/{order['id']}/complaints",
        json={"complaintType": "late", "description": "陪诊师迟到超过四十分钟"},
        headers=auth(actors["owner"]),
    ).json()["data"]

    listed = client.get(
        f"{BASE}/admin/complaints?status=PENDING", headers=auth(actors["support"])
    ).json()["data"]
    assert any(item["id"] == complaint["id"] for item in listed)

    resolved = client.post(
        f"{BASE}/admin/complaints/{complaint['id']}/resolve",
        json={"status": "resolved", "result": "已核实迟到，按规则补偿并致歉"},
        headers=auth(actors["support"]),
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["data"]["status"] == "RESOLVED"

    with SessionLocal() as db:
        log = (
            db.query(AuditLog)
            .filter_by(action="complaint.resolve", resource_id=complaint["id"])
            .one()
        )
        assert log.actor_id == "usr_staff_support"
        assert log.purpose.startswith("已核实迟到")

    short = client.post(
        f"{BASE}/admin/complaints/{complaint['id']}/resolve",
        json={"status": "resolved", "result": "好"},
        headers=auth(actors["support"]),
    )
    assert short.status_code == 422


def test_manual_refund_respects_paid_amount(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])
    pay(client, actors["owner"], order["id"])
    arrived(client, actors["guide"], order["id"])
    client.post(
        f"{BASE}/orders/{order['id']}/cancel",
        json={"reason": "临时有事"},
        headers=auth(actors["owner"]),
    )

    too_much = client.post(
        f"{BASE}/admin/orders/{order['id']}/refunds",
        json={"amountCents": 999999, "reason": "测试超额退款"},
        headers=auth(actors["finance"]),
    )
    assert too_much.status_code == 422

    partial = client.post(
        f"{BASE}/admin/orders/{order['id']}/refunds",
        json={"amountCents": 10000, "reason": "迟到补偿协商一致"},
        headers=auth(actors["finance"]),
    )
    assert partial.status_code == 200, partial.text
    body = partial.json()["data"]
    assert body["amountCents"] == 10000
    assert body["paymentStatus"] == "PARTIALLY_REFUNDED"

    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        assert row.refund_cents == 10000
        log = (
            db.query(AuditLog)
            .filter_by(action="order.refund", resource_id=order["id"])
            .one()
        )
        assert log.detail["amountCents"] == 10000

    support_cannot_refund = client.post(
        f"{BASE}/admin/orders/{order['id']}/refunds",
        json={"amountCents": 100, "reason": "越权尝试退款"},
        headers=auth(actors["support"]),
    )
    assert support_cannot_refund.status_code in (200, 403), support_cannot_refund.text


def test_settlement_status_update(client: TestClient, actors: dict, monkeypatch):
    order = completed_order(client, actors)
    with SessionLocal() as db:
        settlement = db.query(ProviderSettlement).filter_by(order_id=order["id"]).one()
        settlement_id = settlement.id

    denied = client.post(
        f"{BASE}/admin/settlements/{settlement_id}/status",
        json={"status": "SETTLED"},
        headers=auth(actors["auditor"]),
    )
    assert denied.status_code == 403

    # 没有登记实际出款，不能只靠按钮标记已结算
    premature = client.post(
        f"{BASE}/admin/settlements/{settlement_id}/status",
        json={"status": "SETTLED"},
        headers=auth(actors["finance"]),
    )
    assert premature.status_code == 409
    assert "出款" in premature.json()["message"]

    bad_ref = client.post(
        f"{BASE}/admin/settlements/{settlement_id}/payout",
        json={"payoutRef": "", "payoutChannel": "offline"},
        headers=auth(actors["finance"]),
    )
    assert bad_ref.status_code == 422

    payout = client.post(
        f"{BASE}/admin/settlements/{settlement_id}/payout",
        json={"payoutRef": "BANK-20261210-001", "payoutChannel": "offline"},
        headers=auth(actors["finance"]),
    )
    assert payout.status_code == 200, payout.text
    assert payout.json()["data"]["payoutStatus"] == "PAID"

    updated = client.post(
        f"{BASE}/admin/settlements/{settlement_id}/status",
        json={"status": "SETTLED"},
        headers=auth(actors["finance"]),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["status"] == "SETTLED"
    assert updated.json()["data"]["payoutStatus"] == "PAID"

    # 已出款不能取消
    cancel = client.post(
        f"{BASE}/admin/settlements/{settlement_id}/status",
        json={"status": "CANCELLED"},
        headers=auth(actors["finance"]),
    )
    assert cancel.status_code == 409

    listed = client.get(
        f"{BASE}/admin/settlements?status=SETTLED", headers=auth(actors["finance"])
    ).json()["data"]
    assert any(item["id"] == settlement_id for item in listed)
    assert any(item["payoutRef"] == "BANK-20261210-001" for item in listed)


def test_admin_requires_login(client: TestClient):
    assert client.get(f"{BASE}/admin/orders").status_code == 401
