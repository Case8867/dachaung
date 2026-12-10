"""订单相关测试共用流程：建单 → 接单 → 支付 → 履约。

M2 之后订单不再是"接单即服务"，测试必须显式走支付；把这条链路集中在这里，
业务规则变化时只改一处。
"""

import secrets
from datetime import timedelta

from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import beijing_string, digest_token, new_token, utcnow
from app.models import Session as UserSession
from app.models import User

BASE = "/api/v1"


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def issue_token(db, user: User) -> str:
    value = new_token()
    db.add(
        UserSession(
            token_digest=digest_token(value),
            user_id=user.id,
            expires_at=utcnow() + timedelta(hours=2),
        )
    )
    return value


def make_actors(spec: list[tuple[str, str, str]]) -> dict:
    """spec: [(key, user_id, role, guide_id?)] — 返回 {key: token}。"""
    tokens = {}
    with SessionLocal() as db:
        for entry in spec:
            key, user_id, role = entry[0], entry[1], entry[2]
            guide_id = entry[3] if len(entry) > 3 else ""
            user = User(id=user_id, name="用户" + key, role=role, guide_id=guide_id or None)
            db.add(user)
            db.flush()
            tokens[key] = issue_token(db, user)
        db.commit()
    return tokens


def future_visit(days: int = 2) -> str:
    return beijing_string(utcnow() + timedelta(days=days))


def create_payload(**overrides) -> dict:
    payload = {
        "patientId": "self",
        "packageId": "pkg_normal",
        "hospitalId": "hospital_pumch_bj",
        "department": "心内科",
        "visitAt": future_visit(),
        "providerPickMode": "platform",
        "notes": "需要轮椅协助",
        "meeting": {"type": "outpatient_lobby", "detail": "一层服务台旁"},
    }
    payload.update(overrides)
    return payload


def create_order(client: TestClient, token: str, **overrides) -> dict:
    response = client.post(f"{BASE}/orders", json=create_payload(**overrides), headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()["data"]


def accept(client: TestClient, guide_token: str, order_id: str) -> dict:
    response = client.post(f"{BASE}/orders/{order_id}/accept", headers=auth(guide_token))
    assert response.status_code == 200, response.text
    return response.json()["data"]


def pay(
    client: TestClient, token: str, order_id: str, payer: str = "", payer_token: str = ""
) -> dict:
    """创建支付并用 mock 回调确认，返回订单详情。"""
    if payer:
        request = client.post(
            f"{BASE}/orders/{order_id}/family-payment-requests",
            json={"payerUserId": payer},
            headers=auth(token),
        )
        assert request.status_code == 200, request.text
        response = client.post(
            f"{BASE}/family-payment-requests/{request.json()['data']['id']}/pay",
            headers=auth(payer_token or token),
        )
    else:
        response = client.post(f"{BASE}/orders/{order_id}/payments", headers=auth(token))
    assert response.status_code == 200, response.text
    payment = response.json()["data"]
    callback = client.post(
        f"{BASE}/payments/callback/mock",
        json={
            "merchantTradeNo": payment["merchantTradeNo"],
            "tradeNo": "mocktrade-" + secrets.token_hex(4),
            "amountCents": payment["amountCents"],
            "status": "SUCCESS",
            "verified": True,
        },
    )
    assert callback.status_code == 200, callback.text
    detail = client.get(f"{BASE}/orders/{order_id}", headers=auth(token))
    return detail.json()["data"]


def arrived(client: TestClient, guide_token: str, order_id: str) -> dict:
    response = client.post(
        f"{BASE}/orders/{order_id}/events",
        json={"title": "到达医院", "latitude": 39.91, "longitude": 116.4, "accuracy": 20},
        headers=auth(guide_token),
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def finish(client: TestClient, guide_token: str, order_id: str) -> dict:
    response = client.post(
        f"{BASE}/orders/{order_id}/events", json={"title": "完成交接"}, headers=auth(guide_token)
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def completed_order(client: TestClient, tokens: dict, owner_key: str = "owner") -> dict:
    """建单 → 接单 → 支付 → 到院 → 完成交接 → 用户确认完成。"""
    order = create_order(client, tokens[owner_key])
    accept(client, tokens["guide"], order["id"])
    pay(client, tokens[owner_key], order["id"])
    arrived(client, tokens["guide"], order["id"])
    finish(client, tokens["guide"], order["id"])
    response = client.post(
        f"{BASE}/orders/{order['id']}/completion-confirm", headers=auth(tokens[owner_key])
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]
