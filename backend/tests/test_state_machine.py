"""M7.2.5-B：九态状态机与并发冲突回归。"""

import pytest
from fastapi.testclient import TestClient

from app.core import states
from app.core.database import SessionLocal
from app.core.responses import ApiError
from app.models import Order, User
from app.services.order_state import transition
from tests.support import (
    BASE,
    accept,
    arrived,
    auth,
    create_order,
    issue_token,
    make_actors,
    pay,
)


@pytest.fixture
def actors() -> dict:
    return make_actors(
        [
            ("owner", "usr_sm_owner", "user"),
            ("guide", "usr_sm_guide1", "guide", "guide_001"),
            ("other_guide", "usr_sm_guide2", "guide", "guide_002"),
            ("support", "usr_sm_support", "user"),
        ]
    )


@pytest.fixture
def staff_token(actors) -> str:
    with SessionLocal() as db:
        user = User(id="usr_sm_staff", name="客服", role="user", staff_role="support")
        db.add(user)
        db.flush()
        token = issue_token(db, user)
        db.commit()
    return token


def test_legal_transitions_are_in_table():
    assert states.can_transition(states.ORDER_WAIT_PROVIDER, states.ORDER_WAIT_PAYMENT)
    assert states.can_transition(states.ORDER_WAIT_PAYMENT, states.ORDER_WAIT_SERVICE)
    # 已支付的重新匹配订单：接单直接进入待履约
    assert states.can_transition(states.ORDER_WAIT_PROVIDER, states.ORDER_WAIT_SERVICE)
    # 重新匹配回到抢单池
    assert states.can_transition(states.ORDER_WAIT_SERVICE, states.ORDER_WAIT_PROVIDER)
    assert states.can_transition(states.ORDER_IN_SERVICE, states.ORDER_WAIT_PROVIDER)
    # 重匹配超时转客服
    assert states.can_transition(states.ORDER_WAIT_PROVIDER, states.ORDER_AFTERSALE)
    # 售后恢复到原状态
    assert states.can_transition(states.ORDER_AFTERSALE, states.ORDER_IN_SERVICE)


def test_illegal_transitions_rejected():
    assert not states.can_transition(states.ORDER_COMPLETED, states.ORDER_WAIT_SERVICE)
    assert not states.can_transition(states.ORDER_WAIT_PAYMENT, states.ORDER_PENDING_CONFIRM)
    assert not states.can_transition(states.ORDER_CANCELLED, states.ORDER_IN_SERVICE)
    assert not states.can_transition(states.ORDER_COMPLETED, states.ORDER_COMPLETED)


def test_accept_after_cancel_returns_409(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"])
    cancelled = client.post(
        f"{BASE}/orders/{order['id']}/cancel",
        json={"reason": "行程变化"},
        headers=auth(actors["owner"]),
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["data"]["status"] == states.ORDER_CANCELLED

    resp = client.post(f"{BASE}/orders/{order['id']}/accept", headers=auth(actors["guide"]))
    assert resp.status_code == 409, resp.text


def test_cancel_after_completion_rejected(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])
    pay(client, actors["owner"], order["id"])
    arrived(client, actors["guide"], order["id"])
    client.post(
        f"{BASE}/orders/{order['id']}/events", json={"title": "完成交接"},
        headers=auth(actors["guide"]),
    )
    client.post(
        f"{BASE}/orders/{order['id']}/completion-confirm", headers=auth(actors["owner"])
    )
    resp = client.post(
        f"{BASE}/orders/{order['id']}/cancel", json={"reason": "已完成想取消"},
        headers=auth(actors["owner"]),
    )
    assert resp.status_code == 409, resp.text


def test_rematch_returns_to_pool_and_reassign(client: TestClient, actors: dict):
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
    assert rematch.json()["data"]["status"] == states.ORDER_WAIT_PROVIDER
    assert rematch.json()["data"]["guideId"] == ""

    # 已支付订单被重新接单后直接进入待履约
    again = client.post(f"{BASE}/orders/{order['id']}/accept", headers=auth(actors["other_guide"]))
    assert again.status_code == 200, again.text
    assert again.json()["data"]["status"] == states.ORDER_WAIT_SERVICE


def test_stale_transition_conflicts_instead_of_overwriting(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"])
    with SessionLocal() as db:
        stale = db.get(Order, order["id"])  # 仍是 WAIT_PROVIDER
        # 另一个会话先取消
        client.post(
            f"{BASE}/orders/{order['id']}/cancel",
            json={"reason": "并发取消"},
            headers=auth(actors["owner"]),
        )
        with pytest.raises(ApiError) as exc:
            transition(db, stale, states.ORDER_WAIT_PAYMENT)
        assert exc.value.status_code == 409


def test_complaint_resume_restores_pre_aftersale_status(
    client: TestClient, actors: dict, staff_token: str
):
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])
    pay(client, actors["owner"], order["id"])
    arrived(client, actors["guide"], order["id"])

    complaint = client.post(
        f"{BASE}/orders/{order['id']}/complaints",
        json={"complaintType": "service_quality", "description": "服务过程中沟通不畅"},
        headers=auth(actors["owner"]),
    )
    assert complaint.status_code == 200, complaint.text
    detail = client.get(f"{BASE}/orders/{order['id']}", headers=auth(actors["owner"])).json()["data"]
    assert detail["status"] == states.ORDER_AFTERSALE

    resolved = client.post(
        f"{BASE}/admin/complaints/{complaint.json()['data']['id']}/resolve",
        json={"status": "rejected", "result": "核实后投诉不成立，恢复履约", "orderOutcome": "resume"},
        headers=auth(staff_token),
    )
    assert resolved.status_code == 200, resolved.text

    after = client.get(f"{BASE}/orders/{order['id']}", headers=auth(actors["owner"])).json()["data"]
    assert after["status"] == states.ORDER_IN_SERVICE
