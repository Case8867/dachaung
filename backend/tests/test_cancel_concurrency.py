"""M7.2.5-E：取消、违约取消与重匹配终止的并发/一致性。"""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import utcnow
from app.models import Order, ProviderInvitation
from app.models.admin_ops import REPLACEMENT_CANCELLED, REPLACEMENT_PENDING
from app.models.admin_ops import ProviderReplacementRequest
from app.services import late
from tests.support import BASE, accept, arrived, auth, create_order, make_actors, pay


@pytest.fixture
def actors() -> dict:
    return make_actors(
        [
            ("owner", "usr_cc_owner", "user"),
            ("guide", "usr_cc_guide", "guide", "guide_001"),
        ]
    )


def test_duplicate_cancel_is_rejected(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"])
    first = client.post(
        f"{BASE}/orders/{order['id']}/cancel",
        json={"reason": "第一次取消"},
        headers=auth(actors["owner"]),
    )
    assert first.status_code == 200, first.text
    second = client.post(
        f"{BASE}/orders/{order['id']}/cancel",
        json={"reason": "重复取消"},
        headers=auth(actors["owner"]),
    )
    assert second.status_code == 409


def test_cancel_closes_pending_direct_invitation(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"], guideId="guide_001", providerPickMode="direct")
    with SessionLocal() as db:
        invite = db.query(ProviderInvitation).filter_by(order_id=order["id"]).one()
        assert invite.status == "INVITED"

    cancelled = client.post(
        f"{BASE}/orders/{order['id']}/cancel",
        json={"reason": "不想等指定陪诊师"},
        headers=auth(actors["owner"]),
    )
    assert cancelled.status_code == 200, cancelled.text
    with SessionLocal() as db:
        invite = db.query(ProviderInvitation).filter_by(order_id=order["id"]).one()
        assert invite.status == "CANCELLED"


def test_cancel_during_rematch_refunds_full_and_stops_matching(
    client: TestClient, actors: dict
):
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])
    pay(client, actors["owner"], order["id"])
    arrived(client, actors["guide"], order["id"])

    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        row.late_stage = 3
        db.commit()

    rematch = client.post(f"{BASE}/orders/{order['id']}/rematch", headers=auth(actors["owner"]))
    assert rematch.status_code == 200, rematch.text
    assert rematch.json()["data"]["status"] == "WAIT_PROVIDER"

    # 患者可在协调期间立即取消，且因陪诊师违约应全额退款
    cancelled = client.post(
        f"{BASE}/orders/{order['id']}/cancel",
        json={"reason": "陪诊师违约，取消"},
        headers=auth(actors["owner"]),
    )
    assert cancelled.status_code == 200, cancelled.text
    data = cancelled.json()["data"]
    assert data["status"] == "CANCELLED"
    assert data["paymentStatus"] == "REFUNDED"

    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        assert row.status == "CANCELLED"
        assert row.refund_cents == 19900
        assert row.cancel_stage == "PROVIDER_DEFAULT"
        # 取消后定时任务不能再把订单转客服或分配陪诊师
        handled = late.rematch_timeouts(db, utcnow() + timedelta(hours=1))
        assert handled == 0
        assert db.get(Order, order["id"]).status == "CANCELLED"


def test_cancel_closes_pending_replacement_requests(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])
    with SessionLocal() as db:
        db.add(
            ProviderReplacementRequest(
                id="rep_cc_1",
                order_id=order["id"],
                from_provider_id="guide_001",
                to_provider_id="guide_002",
                status=REPLACEMENT_PENDING,
                reason="客服协调更换",
                proposed_by="usr_staff",
            )
        )
        db.commit()

    cancelled = client.post(
        f"{BASE}/orders/{order['id']}/cancel",
        json={"reason": "不需要换人"},
        headers=auth(actors["owner"]),
    )
    assert cancelled.status_code == 200, cancelled.text
    with SessionLocal() as db:
        row = db.get(ProviderReplacementRequest, "rep_cc_1")
        assert row.status == REPLACEMENT_CANCELLED
