import io

import pytest
import segno
from fastapi.testclient import TestClient

from app.core import states
from app.core.database import SessionLocal
from app.models import User
from tests.support import BASE, accept, auth, create_order, make_actors, pay


@pytest.fixture
def actors() -> dict:
    return make_actors(
        [
            ("owner", "usr_health_owner", "user"),
            ("family", "usr_health_family", "user"),
            ("stranger", "usr_health_stranger", "user"),
            ("guide", "usr_health_guide", "guide", "guide_001"),
            ("other_guide", "usr_health_guide2", "guide", "guide_002"),
        ]
    )


def png_bytes(tag: str = "report") -> bytes:
    buffer = io.BytesIO()
    segno.make(tag).save(buffer, kind="png", scale=1, border=0)
    return buffer.getvalue()


def start_batch(client: TestClient, token: str, patient_id: str = "") -> dict:
    payload = {"uploadSource": "album"}
    if patient_id:
        payload["patientId"] = patient_id
    response = client.post(f"{BASE}/upload-batches", json=payload, headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()["data"]


def add_image(client: TestClient, token: str, batch_id: str, tag: str) -> dict:
    response = client.post(
        f"{BASE}/upload-batches/{batch_id}/images",
        files={"file": (tag + ".png", png_bytes(tag), "image/png")},
        headers=auth(token),
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_batch_upload_grouping_and_archive(client: TestClient, actors: dict):
    batch = start_batch(client, actors["owner"])
    first = add_image(client, actors["owner"], batch["id"], "page1")
    second = add_image(client, actors["owner"], batch["id"], "page2")
    assert first["pageOrder"] == 0 and second["pageOrder"] == 1
    assert first["url"].startswith("http://testserver/api/v1/records/files/")

    recognition = client.get(
        f"{BASE}/upload-batches/{batch['id']}/recognition-result", headers=auth(actors["owner"])
    ).json()["data"]
    assert recognition["reviewStatus"] == "pending_manual"
    assert recognition["candidates"] == {}

    confirmed = client.post(
        f"{BASE}/upload-batches/{batch['id']}/confirm",
        json={
            "records": [
                {
                    "title": "血常规",
                    "recordType": "lab",
                    "visitDate": "2026-11-20",
                    "hospital": "宜昌市中心人民医院",
                    "imageIds": [first["id"]],
                },
                {
                    "title": "胸部CT",
                    "recordType": "imaging",
                    "visitDate": "2026-11-20",
                    "imageIds": [second["id"]],
                },
            ]
        },
        headers=auth(actors["owner"]),
    )
    assert confirmed.status_code == 200, confirmed.text
    data = confirmed.json()["data"]
    assert data["batch"]["status"] == "CONFIRMED"
    assert len(data["records"]) == 2
    assert all(item["verificationStatus"] == states.VERIFICATION_AI_PENDING for item in data["records"])
    assert all(item["visitDateProvided"] is True for item in data["records"])

    pending = client.get(
        f"{BASE}/patients/self/records/pending", headers=auth(actors["owner"])
    ).json()["data"]
    assert {item["title"] for item in pending} == {"血常规", "胸部CT"}
    assert all(len(item["images"]) == 1 for item in pending)

    target = data["records"][0]
    renamed = client.put(
        f"{BASE}/records/{target['id']}/metadata",
        json={"hospital": "宜昌市中心人民医院", "department": "内科", "visitDate": "2026-11-21"},
        headers=auth(actors["owner"]),
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["data"]["visitDateProvided"] is True

    archived = client.post(f"{BASE}/records/{target['id']}/confirm", headers=auth(actors["owner"]))
    assert archived.status_code == 200, archived.text
    assert archived.json()["data"]["verificationStatus"] == states.VERIFICATION_USER_CONFIRMED

    pending_after = client.get(
        f"{BASE}/patients/self/records/pending", headers=auth(actors["owner"])
    ).json()["data"]
    assert [item["title"] for item in pending_after] == ["胸部CT"]


def test_confirm_requires_explicit_visit_date(client: TestClient, actors: dict):
    batch = start_batch(client, actors["owner"])
    image = add_image(client, actors["owner"], batch["id"], "nodate")
    confirmed = client.post(
        f"{BASE}/upload-batches/{batch['id']}/confirm",
        json={"records": [{"title": "检查报告", "recordType": "lab", "imageIds": [image["id"]]}]},
        headers=auth(actors["owner"]),
    )
    assert confirmed.status_code == 200, confirmed.text
    record = confirmed.json()["data"]["records"][0]
    assert record["visitDateProvided"] is False

    blocked = client.post(f"{BASE}/records/{record['id']}/confirm", headers=auth(actors["owner"]))
    assert blocked.status_code == 422
    assert "就诊日期" in blocked.json()["message"]

    fixed = client.put(
        f"{BASE}/records/{record['id']}/metadata",
        json={"visitDate": "2026-11-18"},
        headers=auth(actors["owner"]),
    )
    assert fixed.status_code == 200
    archived = client.post(f"{BASE}/records/{record['id']}/confirm", headers=auth(actors["owner"]))
    assert archived.status_code == 200


def test_split_and_merge_images(client: TestClient, actors: dict):
    batch = start_batch(client, actors["owner"])
    first = add_image(client, actors["owner"], batch["id"], "multi1")
    second = add_image(client, actors["owner"], batch["id"], "multi2")
    confirmed = client.post(
        f"{BASE}/upload-batches/{batch['id']}/confirm",
        json={
            "records": [
                {
                    "title": "同一份报告",
                    "recordType": "lab",
                    "visitDate": "2026-11-20",
                    "imageIds": [first["id"], second["id"]],
                }
            ]
        },
        headers=auth(actors["owner"]),
    )
    record = confirmed.json()["data"]["records"][0]

    split = client.post(
        f"{BASE}/records/{record['id']}/split-images",
        json={"imageIds": [second["id"]]},
        headers=auth(actors["owner"]),
    )
    assert split.status_code == 200, split.text
    body = split.json()["data"]
    assert body["newRecord"]["id"] != record["id"]
    assert body["record"]["version"] == 2

    whole_split = client.post(
        f"{BASE}/records/{body['newRecord']['id']}/split-images",
        json={"imageIds": [second["id"]]},
        headers=auth(actors["owner"]),
    )
    assert whole_split.status_code == 422

    merged = client.post(
        f"{BASE}/records/{record['id']}/merge-images",
        json={"imageIds": [second["id"]]},
        headers=auth(actors["owner"]),
    )
    assert merged.status_code == 200, merged.text
    assert merged.json()["data"]["version"] == 3


def test_family_permissions_on_records(client: TestClient, actors: dict):
    batch = start_batch(client, actors["owner"])
    image = add_image(client, actors["owner"], batch["id"], "family")
    record = client.post(
        f"{BASE}/upload-batches/{batch['id']}/confirm",
        json={
            "records": [
                {"title": "报告", "recordType": "lab", "visitDate": "2026-11-20", "imageIds": [image["id"]]}
            ]
        },
        headers=auth(actors["owner"]),
    ).json()["data"]["records"][0]

    profile = client.get(f"{BASE}/patients", headers=auth(actors["owner"])).json()["data"][0]
    denied = client.get(
        f"{BASE}/patients/{profile['id']}/records/pending", headers=auth(actors["family"])
    )
    assert denied.status_code in (403, 404)

    client.post(
        f"{BASE}/patients/{profile['id']}/authorizations",
        json={"granteeUserId": "usr_health_family", "permissionCode": "FAMILY_HEALTH_VIEW"},
        headers=auth(actors["owner"]),
    )
    readable = client.get(
        f"{BASE}/patients/{profile['id']}/records/pending", headers=auth(actors["family"])
    )
    assert readable.status_code == 200

    write_denied = client.put(
        f"{BASE}/records/{record['id']}/metadata",
        json={"title": "改名"},
        headers=auth(actors["family"]),
    )
    assert write_denied.status_code == 403

    stranger = client.get(
        f"{BASE}/patients/{profile['id']}/records/pending", headers=auth(actors["stranger"])
    )
    assert stranger.status_code in (403, 404)


def test_guide_upload_requires_order_consent(client: TestClient, actors: dict):
    order = create_order(client, actors["owner"])
    accept(client, actors["guide"], order["id"])
    pay(client, actors["owner"], order["id"])

    denied = client.post(
        f"{BASE}/upload-batches",
        json={"uploadSource": "order", "orderId": order["id"]},
        headers=auth(actors["guide"]),
    )
    assert denied.status_code == 403

    consented = create_order(client, actors["owner"], providerUploadConsent=True)
    accept(client, actors["other_guide"], consented["id"])
    pay(client, actors["owner"], consented["id"])
    allowed = client.post(
        f"{BASE}/upload-batches",
        json={"uploadSource": "order", "orderId": consented["id"]},
        headers=auth(actors["other_guide"]),
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"]["patientId"] == consented["patientId"]


def test_records_upload_requires_login(client: TestClient):
    assert client.post(f"{BASE}/upload-batches", json={}).status_code == 401
    assert client.get(f"{BASE}/patients/self/records/pending").status_code == 401
