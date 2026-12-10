from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import digest_token, new_token, utcnow
from app.models import (
    AuditLog,
    Order,
    OrderVersion,
    ProviderReplacementRequest,
    ServicePackageVersion,
    Session as UserSession,
    User,
)
from app.services import pricing
from tests.support import (
    BASE,
    accept,
    arrived,
    auth,
    completed_order,
    create_order,
    make_actors,
    pay,
)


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
            ("owner", "usr_console_owner", "user"),
            ("guide", "usr_console_guide", "guide", "guide_001"),
            ("other_guide", "usr_console_guide2", "guide", "guide_002"),
        ]
    )
    with SessionLocal() as db:
        for role in ("admin", "operator", "support", "finance", "auditor"):
            tokens[role] = _staff(db, "usr_staff_" + role, role)
    return tokens


def paid_order(client: TestClient, actors: dict) -> dict:
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])
    return pay(client, actors["owner"], order["id"])


def test_dashboard_counts(client: TestClient, actors: dict):
    create_order(client, actors["owner"])
    data = client.get(f"{BASE}/admin/dashboard", headers=auth(actors["support"])).json()["data"]
    assert data["todayOrders"] >= 1
    assert data["waitProvider"] >= 1
    assert data["pendingProviders"] >= 1
    assert "pendingRefunds" in data


def test_order_filters_and_detail_without_health_data(client: TestClient, actors: dict):
    order = paid_order(client, actors)
    keyword = client.get(
        f"{BASE}/admin/orders?keyword={order['id']}", headers=auth(actors["support"])
    ).json()["data"]
    assert [item["id"] for item in keyword["items"]] == [order["id"]]

    paged = client.get(
        f"{BASE}/admin/orders?limit=1&offset=0", headers=auth(actors["support"])
    ).json()["data"]
    assert paged["limit"] == 1 and paged["offset"] == 0

    detail = client.get(
        f"{BASE}/admin/orders/{order['id']}", headers=auth(actors["support"])
    ).json()["data"]
    assert detail["id"] == order["id"]
    assert detail["events"]
    assert detail["assignments"][0]["providerId"] == "guide_001"
    assert detail["payments"][0]["status"] == "PAID"
    assert "patientId" not in detail
    assert "records" not in detail
    assert all("title" in event for event in detail["events"])


def test_replacement_requires_user_confirmation(client: TestClient, actors: dict):
    order = paid_order(client, actors)
    proposed = client.post(
        f"{BASE}/admin/orders/{order['id']}/replacement-requests",
        json={"toProviderId": "guide_002", "reason": "陪诊师临时有急事，协调更换"},
        headers=auth(actors["support"]),
    )
    assert proposed.status_code == 200, proposed.text
    replacement = proposed.json()["data"]
    assert replacement["status"] == "PENDING_USER_CONFIRM"

    # 用户确认前订单仍是原陪诊师
    before = client.get(f"{BASE}/admin/orders/{order['id']}", headers=auth(actors["support"]))
    assert before.json()["data"]["guideName"] == "周女士"

    pending = client.get(
        f"{BASE}/orders/{order['id']}/provider-replacement", headers=auth(actors["owner"])
    ).json()["data"]
    assert pending["id"] == replacement["id"]

    duplicated = client.post(
        f"{BASE}/admin/orders/{order['id']}/replacement-requests",
        json={"toProviderId": "guide_002", "reason": "重复申请应该被拒绝"},
        headers=auth(actors["support"]),
    )
    assert duplicated.status_code == 409

    confirmed = client.post(
        f"{BASE}/orders/{order['id']}/provider-replacement/confirm",
        json={"requestId": replacement["id"], "accept": True},
        headers=auth(actors["owner"]),
    )
    assert confirmed.status_code == 200, confirmed.text
    body = confirmed.json()["data"]
    assert body["order"]["guideId"] == "guide_002"
    assert body["order"]["id"] == order["id"]

    with SessionLocal() as db:
        row = db.get(ProviderReplacementRequest, replacement["id"])
        assert row.status == "CONFIRMED"
        log = (
            db.query(AuditLog)
            .filter_by(action="order.replacement.confirm", resource_id=order["id"])
            .one()
        )
        assert log.actor_id == "usr_console_owner"

    again = client.post(
        f"{BASE}/orders/{order['id']}/provider-replacement/confirm",
        json={"requestId": replacement["id"], "accept": True},
        headers=auth(actors["owner"]),
    )
    assert again.status_code == 409


def test_provider_review_and_records(client: TestClient, actors: dict):
    listed = client.get(
        f"{BASE}/admin/providers?status=pending", headers=auth(actors["operator"])
    ).json()["data"]
    assert any(item["id"] == "guide_pending_001" for item in listed)

    from app.models import Guide

    with SessionLocal() as db:
        db.add(User(id="usr_new_guide", name="新陪诊师", role="guide", guide_id="guide_new", review_status="pending"))
        db.flush()
        db.add(
            Guide(
                id="guide_new",
                user_id="usr_new_guide",
                name="新陪诊师",
                city="",
                review_status="pending",
                service_status="paused",
            )
        )
        db.commit()

    incomplete = client.post(
        f"{BASE}/admin/providers/guide_new/review",
        json={"reviewStatus": "approved"},
        headers=auth(actors["operator"]),
    )
    assert incomplete.status_code == 422

    approved = client.post(
        f"{BASE}/admin/providers/guide_new/review",
        json={
            "reviewStatus": "approved",
            "city": "北京市",
            "hospitalIds": ["hospital_pumch_bj"],
            "reason": "资质与培训核验通过",
        },
        headers=auth(actors["operator"]),
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["data"]["reviewStatus"] == "approved"

    credential = client.post(
        f"{BASE}/admin/providers/guide_001/credentials",
        json={"credentialType": "健康证", "credentialNo": "JK2026123"},
        headers=auth(actors["operator"]),
    ).json()["data"]
    reviewed = client.post(
        f"{BASE}/admin/credentials/{credential['id']}/review",
        json={"status": "APPROVED", "note": "原件已核验"},
        headers=auth(actors["operator"]),
    )
    assert reviewed.json()["data"]["status"] == "APPROVED"

    client.post(
        f"{BASE}/admin/providers/guide_001/trainings",
        json={"course": "陪诊服务规范", "examResult": "PASS", "completedAt": "2026-11-01"},
        headers=auth(actors["operator"]),
    )
    client.post(
        f"{BASE}/admin/providers/guide_001/violations",
        json={"violationType": "late", "description": "迟到超过 30 分钟", "orderId": "order-x"},
        headers=auth(actors["operator"]),
    )
    detail = client.get(
        f"{BASE}/admin/providers/guide_001", headers=auth(actors["support"])
    ).json()["data"]
    assert len(detail["credentials"]) == 1
    assert detail["trainings"][0]["course"] == "陪诊服务规范"
    assert len(detail["violations"]) == 1

    support_cannot_review = client.post(
        f"{BASE}/admin/providers/guide_001/review",
        json={"reviewStatus": "rejected"},
        headers=auth(actors["support"]),
    )
    assert support_cannot_review.status_code == 403


def test_directory_crud_and_public_visibility(client: TestClient, actors: dict):
    city = client.post(
        f"{BASE}/admin/cities",
        json={"name": "宜昌市", "aliases": ["宜昌"], "latitude": 30.6919, "longitude": 111.2865},
        headers=auth(actors["operator"]),
    )
    assert city.status_code == 200, city.text

    hospital = client.post(
        f"{BASE}/admin/hospitals",
        json={
            "name": "宜昌市中心人民医院",
            "city": "宜昌市",
            "address": "宜昌市西陵区",
            "status": "active",
            "verified": True,
        },
        headers=auth(actors["operator"]),
    ).json()["data"]
    assert hospital["lastVerifiedAt"]

    branch = client.post(
        f"{BASE}/admin/hospitals/{hospital['id']}/branches",
        json={"name": "本部", "address": "西陵区某路 1 号", "latitude": 30.69, "longitude": 111.28, "verified": True},
        headers=auth(actors["operator"]),
    ).json()["data"]

    client.post(
        f"{BASE}/admin/branches/{branch['id']}/departments",
        json={"name": "心内科"},
        headers=auth(actors["operator"]),
    )
    channel = client.post(
        f"{BASE}/admin/branches/{branch['id']}/booking-channels",
        json={"type": "公众号", "officialUrl": "https://example.org"},
        headers=auth(actors["operator"]),
    ).json()["data"]

    detail = client.get(
        f"{BASE}/admin/hospitals/{hospital['id']}", headers=auth(actors["operator"])
    ).json()["data"]
    assert detail["branches"][0]["departments"][0]["name"] == "心内科"
    assert detail["branches"][0]["channels"][0]["type"] == "公众号"

    public = client.get(
        f"{BASE}/directory/hospitals?city=宜昌", headers=auth(actors["owner"])
    ).json()["data"]
    assert any(item["name"] == "宜昌市中心人民医院" for item in public)

    removed = client.delete(
        f"{BASE}/admin/departments/{detail['branches'][0]['departments'][0]['id']}",
        headers=auth(actors["operator"]),
    )
    assert removed.status_code == 200
    client.delete(
        f"{BASE}/admin/booking-channels/{channel['id']}", headers=auth(actors["operator"])
    )

    finance_denied = client.post(
        f"{BASE}/admin/cities", json={"name": "荆州市"}, headers=auth(actors["finance"])
    )
    assert finance_denied.status_code == 403


def test_price_versions_do_not_touch_history(client: TestClient, actors: dict):
    order = paid_order(client, actors)
    before = order["amountCents"]

    versions = client.get(f"{BASE}/admin/packages", headers=auth(actors["operator"])).json()["data"]
    normal = next(item for item in versions if item["code"] == "normal")
    assert len(normal["versions"]) == 1

    created = client.post(
        f"{BASE}/admin/packages/{normal['id']}/versions",
        json={"priceCents": 25900, "reason": "成本调整"},
        headers=auth(actors["operator"]),
    )
    assert created.status_code == 200, created.text
    assert created.json()["data"]["priceCents"] == 25900

    with SessionLocal() as db:
        old = (
            db.query(ServicePackageVersion)
            .filter_by(package_id=normal["id"], version=1)
            .one()
        )
        assert old.effective_to is not None
        assert db.get(Order, order["id"]).amount_cents == before

    refreshed = client.get(
        f"{BASE}/admin/packages", headers=auth(actors["operator"])
    ).json()["data"]
    normal_after = next(item for item in refreshed if item["code"] == "normal")
    assert len(normal_after["versions"]) == 2
    assert normal_after["versions"][0]["priceCents"] == 25900

    rule = client.post(
        f"{BASE}/admin/commission-rules",
        json={"ratePercent": 15, "reason": "新一年度抽成"},
        headers=auth(actors["finance"]),
    )
    assert rule.status_code == 200, rule.text
    assert rule.json()["data"]["rateBp"] == 1500

    duplicated = client.post(
        f"{BASE}/admin/commission-rules",
        json={"rateBp": 1500},
        headers=auth(actors["finance"]),
    )
    assert duplicated.status_code == 409

    operator_denied = client.post(
        f"{BASE}/admin/commission-rules", json={"rateBp": 900}, headers=auth(actors["operator"])
    )
    assert operator_denied.status_code == 403


def test_finance_lists_and_staff_management(client: TestClient, actors: dict):
    order = completed_order(client, actors)
    payments = client.get(
        f"{BASE}/admin/payments?orderId={order['id']}", headers=auth(actors["finance"])
    ).json()["data"]
    assert payments["items"][0]["amountCents"] == order["amountCents"]

    refund = client.post(
        f"{BASE}/admin/orders/{order['id']}/refunds",
        json={"amountCents": 5000, "reason": "服务体验补偿"},
        headers=auth(actors["finance"]),
    )
    assert refund.status_code == 200, refund.text

    refunds = client.get(
        f"{BASE}/admin/refunds?orderId={order['id']}", headers=auth(actors["finance"])
    ).json()["data"]
    assert refunds["items"][0]["amountCents"] == 5000

    staff = client.get(f"{BASE}/admin/staff", headers=auth(actors["admin"])).json()["data"]
    assert len(staff) >= 5

    promoted = client.post(
        f"{BASE}/admin/staff/usr_console_owner/role",
        json={"staffRole": "support", "reason": "新增客服"},
        headers=auth(actors["admin"]),
    )
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["data"]["staffRole"] == "support"

    self_change = client.post(
        f"{BASE}/admin/staff/usr_staff_admin/role",
        json={"staffRole": "admin"},
        headers=auth(actors["admin"]),
    )
    assert self_change.status_code == 422

    support_cannot_promote = client.post(
        f"{BASE}/admin/staff/usr_console_guide/role",
        json={"staffRole": "admin"},
        headers=auth(actors["support"]),
    )
    assert support_cannot_promote.status_code == 403

    info = client.get(f"{BASE}/admin/system-info", headers=auth(actors["finance"])).json()["data"]
    assert info["paymentChannel"] == "mock"
    assert "wechatPayApiV3Key" not in info
    assert "orderPayWindowMinutes" in info


def test_role_matrix_spot_checks(client: TestClient, actors: dict):
    order = completed_order(client, actors)

    assert client.get(f"{BASE}/admin/orders", headers=auth(actors["auditor"])).status_code == 403
    assert client.post(
        f"{BASE}/admin/orders/{order['id']}/refunds",
        json={"amountCents": 100, "reason": "审计不应能退款"},
        headers=auth(actors["auditor"]),
    ).status_code == 403
    assert client.get(
        f"{BASE}/admin/settlements", headers=auth(actors["support"])
    ).status_code == 403
    assert client.post(
        f"{BASE}/admin/complaints/whatever/resolve",
        json={"status": "resolved", "result": "财务不应处理投诉"},
        headers=auth(actors["finance"]),
    ).status_code == 403
    assert client.get(
        f"{BASE}/admin/audit-logs", headers=auth(actors["support"])
    ).status_code == 403


def test_sensitive_endpoints_absent_and_login_required(client: TestClient):
    assert client.get(f"{BASE}/admin/orders").status_code == 401
    # 后台没有任何病历正文/AI 会话读取接口
    for path in (
        "/admin/records",
        "/admin/patients/self/records/pending",
        "/admin/ai/conversations",
        "/admin/health-records",
    ):
        assert client.get(f"{BASE}{path}").status_code in (401, 404)
