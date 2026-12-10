"""M7.2.5-F：陪诊师接单资格、忙碌互斥与服务范围。"""

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.models import Guide
from tests.support import BASE, accept, auth, create_order, create_payload, make_actors, pay


@pytest.fixture
def actors() -> dict:
    return make_actors(
        [
            ("owner", "usr_fe_owner", "user"),
            ("guide", "usr_fe_guide1", "guide", "guide_001"),
            ("guide2", "usr_fe_guide2", "guide", "guide_002"),
            ("guide_sh", "usr_fe_guide3", "guide", "guide_003"),
        ]
    )


def _set_service_status(guide_id: str, status: str) -> None:
    with SessionLocal() as db:
        row = db.get(Guide, guide_id)
        row.service_status = status
        db.commit()


def test_paused_guide_cannot_browse_or_accept(client: TestClient, actors: dict):
    _set_service_status("guide_001", "paused")
    order = create_order(client, actors["owner"])

    square = client.get(f"{BASE}/orders/available", headers=auth(actors["guide"]))
    assert square.status_code == 403

    resp = client.post(f"{BASE}/orders/{order['id']}/accept", headers=auth(actors["guide"]))
    assert resp.status_code == 403, resp.text


def test_busy_guide_cannot_take_second_order(client: TestClient, actors: dict):
    first = create_order(client, actors["owner"])
    accept(client, actors["guide"], first["id"])
    pay(client, actors["owner"], first["id"])  # 进入 WAIT_SERVICE，占用陪诊师

    second = create_order(client, actors["owner"])
    resp = client.post(f"{BASE}/orders/{second['id']}/accept", headers=auth(actors["guide"]))
    assert resp.status_code == 409, resp.text
    assert "进行中" in resp.json()["message"]


def test_out_of_city_guide_cannot_accept(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"])  # 北京协和
    resp = client.post(f"{BASE}/orders/{order['id']}/accept", headers=auth(actors["guide_sh"]))
    assert resp.status_code == 409, resp.text


def test_direct_order_rejects_out_of_scope_hospital(client: TestClient, actors: dict):
    payload = create_payload(
        hospitalId="hospital_tongren_bj",
        department="心内科",
        providerPickMode="direct",
        guideId="guide_002",  # 不服务同仁医院
    )
    resp = client.post(f"{BASE}/orders", json=payload, headers=auth(actors["owner"]))
    assert resp.status_code == 422, resp.text
    assert "不服务" in resp.json()["message"]


def test_cancel_frees_busy_state(client: TestClient, actors: dict):
    first = create_order(client, actors["owner"])
    accept(client, actors["guide"], first["id"])
    client.post(
        f"{BASE}/orders/{first['id']}/cancel",
        json={"reason": "临时有事"},
        headers=auth(actors["owner"]),
    )
    # 取消后不再占用，可接新单
    second = create_order(client, actors["owner"])
    accepted = client.post(f"{BASE}/orders/{second['id']}/accept", headers=auth(actors["guide"]))
    assert accepted.status_code == 200, accepted.text
