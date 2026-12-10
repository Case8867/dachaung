"""M7.2.7：健康档案权限、共享绑定校验、一次性令牌与审计。"""

import io
from datetime import timedelta

import pytest
import segno
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import utcnow
from app.models import AuditLog, Binding, DownloadToken, FamilyAuthorization, RecordGrant
from tests.support import BASE, auth, make_actors


def png_bytes(tag: str = "report") -> bytes:
    buffer = io.BytesIO()
    segno.make(tag).save(buffer, kind="png", scale=1, border=0)
    return buffer.getvalue()


OWNER_ID = "usr_hs_owner"
FAMILY_ID = "usr_hs_family"
FAMILY2_ID = "usr_hs_family2"
STRANGER_ID = "usr_hs_stranger"
OWNER2_ID = "usr_hs_owner2"
GUIDE_ID = "usr_hs_guide"

@pytest.fixture
def actors() -> dict:
    return make_actors(
        [
            ("owner", "usr_hs_owner", "user"),
            ("family", "usr_hs_family", "user"),
            ("family2", "usr_hs_family2", "user"),
            ("stranger", "usr_hs_stranger", "user"),
            ("owner2", "usr_hs_owner2", "user"),
            ("guide", "usr_hs_guide", "guide", "guide_001"),
        ]
    )


def bind(requester: str, target: str, state: str = "active", binding_id: str | None = None) -> str:
    bid = binding_id or f"bd_{requester}_{target}"
    with SessionLocal() as db:
        db.add(Binding(id=bid, requester_id=requester, target_id=target, state=state))
        db.commit()
    return bid


def self_patient(client: TestClient, token: str) -> str:
    rows = client.get(f"{BASE}/patients", headers=auth(token)).json()["data"]
    return rows[0]["id"]


def grant(client: TestClient, token: str, patient_id: str, grantee: str, code: str, expires_at=None) -> dict:
    body = {"granteeUserId": grantee, "permissionCode": code}
    if expires_at is not None:
        body["expiresAt"] = expires_at
    resp = client.post(
        f"{BASE}/patients/{patient_id}/authorizations", json=body, headers=auth(token)
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def upload(client: TestClient, token: str, tag: str = "report", patient_id: str = "") -> dict:
    data = {"title": "检验报告", "visitDate": "2026-10-21"}
    if patient_id:
        data["patientId"] = patient_id
    resp = client.post(
        f"{BASE}/records/upload",
        files={"file": (tag + ".png", png_bytes(tag), "image/png")},
        data=data,
        headers=auth(token),
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def audit_actions() -> list[str]:
    with SessionLocal() as db:
        return [row.action for row in db.query(AuditLog).all()]


# ---------- 解绑全量撤销 ----------


def test_unbind_revokes_all_codes_and_record_grants(client: TestClient, actors: dict):
    bind(FAMILY_ID, OWNER_ID, binding_id="bd_full")
    pid = self_patient(client, actors["owner"])
    for code in ("FAMILY_HEALTH_VIEW", "FAMILY_MEDICATION_MANAGE", "FAMILY_ORDER_PAY"):
        grant(client, actors["owner"], pid, FAMILY_ID, code)
    record = upload(client, actors["owner"])
    shared = client.post(
        f"{BASE}/records/{record['id']}/grants",
        json={"recipientId": FAMILY_ID, "expiresInDays": 7},
        headers=auth(actors["owner"]),
    )
    assert shared.status_code == 200, shared.text

    revoked = client.post(f"{BASE}/bindings/bd_full/revoke", headers=auth(actors["owner"]))
    assert revoked.status_code == 200

    with SessionLocal() as db:
        rows = db.query(FamilyAuthorization).filter_by(
            patient_id=pid, grantee_user_id=FAMILY_ID
        ).all()
        assert rows and all(r.status != "active" for r in rows), [(r.permission_code, r.status) for r in rows]
        grants = db.query(RecordGrant).filter_by(
            owner_id=OWNER_ID, recipient_id=FAMILY_ID
        ).all()
        assert grants and all(g.revoked_at is not None for g in grants)

    # 解绑后不能再看档案、用药，也不能通过共享读取
    assert client.get(f"{BASE}/patients/{pid}/records", headers=auth(actors["family"])).status_code == 403
    assert client.get(f"{BASE}/records/{record['id']}", headers=auth(actors["family"])).status_code == 404


def test_unbind_does_not_touch_other_family_or_patients(client: TestClient, actors: dict):
    bind(FAMILY_ID, OWNER_ID, binding_id="bd_a")
    bind(FAMILY2_ID, OWNER_ID, binding_id="bd_b")
    bind(FAMILY_ID, OWNER2_ID, binding_id="bd_c")
    pid = self_patient(client, actors["owner"])
    pid2 = self_patient(client, actors["owner2"])
    grant(client, actors["owner"], pid, FAMILY_ID, "FAMILY_HEALTH_VIEW")
    grant(client, actors["owner"], pid, FAMILY2_ID, "FAMILY_HEALTH_VIEW")
    grant(client, actors["owner2"], pid2, FAMILY_ID, "FAMILY_HEALTH_VIEW")

    client.post(f"{BASE}/bindings/bd_a/revoke", headers=auth(actors["owner"]))

    assert client.get(f"{BASE}/patients/{pid}/records", headers=auth(actors["family2"])).status_code == 200
    assert client.get(f"{BASE}/patients/{pid2}/records", headers=auth(actors["family"])).status_code == 200


def test_repeat_unbind_is_idempotent(client: TestClient, actors: dict):
    bind(FAMILY_ID, OWNER_ID, binding_id="bd_idem")
    first = client.post(f"{BASE}/bindings/bd_idem/revoke", headers=auth(actors["owner"]))
    second = client.post(f"{BASE}/bindings/bd_idem/revoke", headers=auth(actors["owner"]))
    assert first.status_code == 200 and second.status_code == 200
    assert second.json()["data"]["state"] == "revoked"


# ---------- HEALTH_VIEW 档案读取 ----------


def test_family_health_view_reads_archived_records(client: TestClient, actors: dict):
    bind(FAMILY_ID, OWNER_ID)
    pid = self_patient(client, actors["owner"])
    grant(client, actors["owner"], pid, FAMILY_ID, "FAMILY_HEALTH_VIEW")
    record = upload(client, actors["owner"])

    listing = client.get(f"{BASE}/patients/{pid}/records", headers=auth(actors["family"]))
    assert listing.status_code == 200, listing.text
    assert [r["id"] for r in listing.json()["data"]] == [record["id"]]

    detail = client.get(f"{BASE}/records/{record['id']}", headers=auth(actors["family"]))
    assert detail.status_code == 200
    # 详情返回一次性下载地址
    assert detail.json()["data"]["previewUrl"]


def test_family_without_health_view_or_binding_denied(client: TestClient, actors: dict):
    pid = self_patient(client, actors["owner"])
    # 未授权
    assert client.get(f"{BASE}/patients/{pid}/records", headers=auth(actors["family"])).status_code == 403
    # 授权但无绑定
    grant(client, actors["owner"], pid, FAMILY_ID, "FAMILY_HEALTH_VIEW")
    assert client.get(f"{BASE}/patients/{pid}/records", headers=auth(actors["family"])).status_code == 403
    # 有绑定但无授权
    bind(STRANGER_ID, OWNER_ID)
    assert client.get(f"{BASE}/patients/{pid}/records", headers=auth(actors["stranger"])).status_code == 403


def test_expired_authorization_cannot_read(client: TestClient, actors: dict):
    bind(FAMILY_ID, OWNER_ID)
    pid = self_patient(client, actors["owner"])
    grant(client, actors["owner"], pid, FAMILY_ID, "FAMILY_HEALTH_VIEW")
    with SessionLocal() as db:
        row = db.query(FamilyAuthorization).filter_by(
            patient_id=pid, grantee_user_id=FAMILY_ID, permission_code="FAMILY_HEALTH_VIEW"
        ).one()
        row.expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
    assert client.get(f"{BASE}/patients/{pid}/records", headers=auth(actors["family"])).status_code == 403
    # 过期授权不出现在患者列表
    listed = client.get(f"{BASE}/patients", headers=auth(actors["family"])).json()["data"]
    assert pid not in [row["id"] for row in listed]


def test_owner_self_access_unchanged(client: TestClient, actors: dict):
    pid = self_patient(client, actors["owner"])
    record = upload(client, actors["owner"])
    assert client.get(f"{BASE}/patients/{pid}/records", headers=auth(actors["owner"])).status_code == 200
    assert client.get(f"{BASE}/records/{record['id']}", headers=auth(actors["owner"])).status_code == 200


def test_patient_a_cannot_read_patient_b(client: TestClient, actors: dict):
    pid_b = self_patient(client, actors["owner2"])
    record_b = upload(client, actors["owner2"])
    assert client.get(f"{BASE}/patients/{pid_b}/records", headers=auth(actors["owner"])).status_code == 403
    assert client.get(f"{BASE}/records/{record_b['id']}", headers=auth(actors["owner"])).status_code == 404


# ---------- 一次性令牌 ----------


def test_token_is_single_use(client: TestClient, actors: dict):
    record = upload(client, actors["owner"])
    url = client.get(f"{BASE}/records/{record['id']}", headers=auth(actors["owner"])).json()["data"]["previewUrl"]
    path, query = url.split("?", 1)
    first = client.get(f"{path}?{query}")
    assert first.status_code == 200
    second = client.get(f"{path}?{query}")
    assert second.status_code == 403
    assert "已使用" in second.json()["message"]


def test_expired_and_forged_token_rejected(client: TestClient, actors: dict):
    record = upload(client, actors["owner"])
    url = client.get(f"{BASE}/records/{record['id']}", headers=auth(actors["owner"])).json()["data"]["previewUrl"]
    path, query = url.split("?", 1)
    token_value = query.split("=", 1)[1]
    with SessionLocal() as db:
        row = db.query(DownloadToken).filter_by(token=token_value).one()
        row.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    assert client.get(f"{path}?{query}").status_code == 403
    assert client.get(f"{path}?token=forged").status_code == 403


def test_revoke_after_issue_blocks_download(client: TestClient, actors: dict):
    bind(FAMILY_ID, OWNER_ID)
    pid = self_patient(client, actors["owner"])
    grant(client, actors["owner"], pid, FAMILY_ID, "FAMILY_HEALTH_VIEW")
    record = upload(client, actors["owner"])
    url = client.get(f"{BASE}/records/{record['id']}", headers=auth(actors["family"])).json()["data"]["previewUrl"]
    path, query = url.split("?", 1)

    client.delete(
        f"{BASE}/patients/{pid}/authorizations/"
        + client.get(f"{BASE}/patients/{pid}/authorizations", headers=auth(actors["owner"])).json()["data"][0]["id"],
        headers=auth(actors["owner"]),
    )
    assert client.get(f"{path}?{query}").status_code == 403


# ---------- 陪诊师边界 ----------


def _order_with_consent(client, actors, complete: bool = False) -> dict:
    from tests.support import accept, arrived, auth as auth_h, create_order, pay

    order = create_order(
        client, actors["owner"], providerUploadConsent=True, medicationPickupConsent=True
    )
    accept(client, actors["guide"], order["id"])
    pay(client, actors["owner"], order["id"])
    arrived(client, actors["guide"], order["id"])
    if complete:
        client.post(
            f"{BASE}/orders/{order['id']}/events",
            json={"title": "完成交接"},
            headers=auth_h(actors["guide"]),
        )
        client.post(
            f"{BASE}/orders/{order['id']}/completion-confirm",
            headers=auth_h(actors["owner"]),
        )
    return client.get(f"{BASE}/orders/{order['id']}", headers=auth(actors["owner"])).json()["data"]


def test_guide_can_append_while_order_active(client: TestClient, actors: dict):
    order = _order_with_consent(client, actors)
    batch = client.post(
        f"{BASE}/upload-batches",
        json={"uploadSource": "order", "orderId": order["id"]},
        headers=auth(actors["guide"]),
    ).json()["data"]
    first = client.post(
        f"{BASE}/upload-batches/{batch['id']}/images",
        files={"file": ("a.png", png_bytes("a"), "image/png")},
        headers=auth(actors["guide"]),
    )
    assert first.status_code == 200, first.text


def test_guide_cannot_append_after_order_finished(client: TestClient, actors: dict):
    order = _order_with_consent(client, actors)
    batch = client.post(
        f"{BASE}/upload-batches",
        json={"uploadSource": "order", "orderId": order["id"]},
        headers=auth(actors["guide"]),
    ).json()["data"]
    client.post(
        f"{BASE}/orders/{order['id']}/events",
        json={"title": "完成交接"},
        headers=auth(actors["guide"]),
    )
    client.post(
        f"{BASE}/orders/{order['id']}/completion-confirm", headers=auth(actors["owner"])
    )
    resp = client.post(
        f"{BASE}/upload-batches/{batch['id']}/images",
        files={"file": ("b.png", png_bytes("b"), "image/png")},
        headers=auth(actors["guide"]),
    )
    assert resp.status_code == 409


def test_guide_cannot_download_image_after_order_finished(client: TestClient, actors: dict):
    order = _order_with_consent(client, actors)
    batch = client.post(
        f"{BASE}/upload-batches",
        json={"uploadSource": "order", "orderId": order["id"]},
        headers=auth(actors["guide"]),
    ).json()["data"]
    image = client.post(
        f"{BASE}/upload-batches/{batch['id']}/images",
        files={"file": ("c.png", png_bytes("c"), "image/png")},
        headers=auth(actors["guide"]),
    ).json()["data"]
    path, query = image["url"].split("?", 1)

    client.post(
        f"{BASE}/orders/{order['id']}/events",
        json={"title": "完成交接"},
        headers=auth(actors["guide"]),
    )
    client.post(
        f"{BASE}/orders/{order['id']}/completion-confirm", headers=auth(actors["owner"])
    )
    assert client.get(f"{path}?{query}").status_code == 403


# ---------- 审计 ----------


def test_audit_covers_grant_revoke_view_download(client: TestClient, actors: dict):
    bind(FAMILY_ID, OWNER_ID)
    pid = self_patient(client, actors["owner"])
    auth_row = grant(client, actors["owner"], pid, FAMILY_ID, "FAMILY_HEALTH_VIEW")
    record = upload(client, actors["owner"])
    url = client.get(f"{BASE}/records/{record['id']}", headers=auth(actors["family"])).json()["data"]["previewUrl"]
    path, query = url.split("?", 1)
    client.get(f"{path}?{query}")
    client.delete(
        f"{BASE}/patients/{pid}/authorizations/{auth_row['id']}", headers=auth(actors["owner"])
    )
    client.post(f"{BASE}/bindings/bd_{FAMILY_ID}_{OWNER_ID}/revoke", headers=auth(actors["owner"]))

    actions = audit_actions()
    for action in ("auth.grant", "auth.revoke", "binding.revoke", "record.view", "record.download"):
        assert action in actions, action
    with SessionLocal() as db:
        for row in db.query(AuditLog).all():
            blob = str(row.detail)
            assert "token=" not in blob
            assert png_bytes("report")[:8].hex() not in blob
