import io
from datetime import timedelta
from urllib.parse import urlparse, parse_qs

import pytest
import segno
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import digest_token, new_token, utcnow
from app.models import Session as UserSession
from app.models import User


@pytest.fixture
def tokens() -> dict:
    with SessionLocal() as db:
        owner = User(id="usr_record_owner", name="李女士", role="user")
        other = User(id="usr_record_other", name="王女士", role="user")
        guide = User(id="usr_guide_001", name="周女士", role="guide", guide_id="guide_001")
        db.add_all([owner, other, guide])
        db.flush()
        result = {}
        for name, user in (("owner", owner), ("other", other), ("guide", guide)):
            token = new_token()
            db.add(
                UserSession(
                    token_digest=digest_token(token),
                    user_id=user.id,
                    expires_at=utcnow() + timedelta(hours=2),
                )
            )
            result[name] = token
        db.commit()
        return result


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def png_bytes() -> bytes:
    buffer = io.BytesIO()
    segno.make("record-qr").save(buffer, kind="png", scale=1, border=0)
    return buffer.getvalue()


def test_record_upload_list_detail_and_signed_file(client: TestClient, tokens: dict):
    data = png_bytes()
    uploaded = client.post(
        "/api/v1/records/upload",
        files={"file": ("report.png", data, "image/png")},
        data={"title": "检验报告", "visitDate": "2026-10-21"},
        headers=auth(tokens["owner"]),
    )
    assert uploaded.status_code == 200, uploaded.text
    item = uploaded.json()["data"]
    assert item["title"] == "检验报告"
    assert item["patientName"] == "李女士"
    assert item["recordDate"] == "2026-10-21"
    assert "previewUrl" not in item

    records = client.get("/api/v1/records", headers=auth(tokens["owner"]))
    assert len(records.json()["data"]) == 1

    detail = client.get(f"/api/v1/records/{item['id']}", headers=auth(tokens["owner"]))
    assert detail.status_code == 200
    url = detail.json()["data"]["previewUrl"]
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    assert parsed.path.startswith("/api/v1/records/files/")
    assert query["expires"] and query["signature"]

    image = client.get(parsed.path + "?" + parsed.query)
    assert image.status_code == 200, image.text
    assert image.content == data
    assert image.headers["content-type"] == "image/png"
    assert image.headers["Cache-Control"] == "no-store"

    tampered = client.get(
        parsed.path + f"?expires={query['expires'][0]}&signature=deadbeef"
    )
    assert tampered.status_code == 403

    expired = client.get(
        parsed.path + f"?expires=1&signature={query['signature'][0]}"
    )
    assert expired.status_code == 403

    other = client.get(f"/api/v1/records/{item['id']}", headers=auth(tokens["other"]))
    assert other.status_code == 404

    guide = client.get("/api/v1/records", headers=auth(tokens["guide"]))
    assert guide.status_code == 403


def test_record_upload_validation(client: TestClient, tokens: dict):
    fake = client.post(
        "/api/v1/records/upload",
        files={"file": ("report.png", b"not-an-image", "image/png")},
        data={"title": "检验报告", "visitDate": "2026-10-21"},
        headers=auth(tokens["owner"]),
    )
    assert fake.status_code == 422

    oversized = client.post(
        "/api/v1/records/upload",
        files={"file": ("big.png", b"\x89PNG\r\n\x1a\n" + b"0" * (10 * 1024 * 1024), "image/png")},
        data={"title": "检验报告", "visitDate": "2026-10-21"},
        headers=auth(tokens["owner"]),
    )
    assert oversized.status_code == 413


def test_record_upload_requires_explicit_visit_date(client: TestClient, tokens: dict):
    """手册 11.3：不得用上传时间冒充就诊日期。"""
    missing = client.post(
        "/api/v1/records/upload",
        files={"file": ("report.png", png_bytes(), "image/png")},
        data={"title": "检验报告"},
        headers=auth(tokens["owner"]),
    )
    assert missing.status_code == 422

    future = client.post(
        "/api/v1/records/upload",
        files={"file": ("report.png", png_bytes(), "image/png")},
        data={"title": "检验报告", "visitDate": "2999-01-01"},
        headers=auth(tokens["owner"]),
    )
    assert future.status_code == 422


def test_records_require_login(client: TestClient):
    assert client.get("/api/v1/records").status_code == 401


def test_json_record_create_list_and_detail(client: TestClient, tokens: dict):
    """前端 api.createRecord（store.addRecord 的 api 分支）按此字段建档。"""
    created = client.post(
        "/api/v1/records",
        json={
            "title": "心电图检查报告",
            "hospital": "东城人民医院",
            "patientName": "王阿姨",
            "recordDate": "2026-10-21",
        },
        headers=auth(tokens["owner"]),
    )
    assert created.status_code == 200, created.text
    item = created.json()["data"]
    assert item["title"] == "心电图检查报告"
    assert item["hospital"] == "东城人民医院"
    assert item["patientName"] == "王阿姨"
    assert item["recordDate"] == "2026-10-21"
    assert "previewUrl" not in item

    records = client.get("/api/v1/records", headers=auth(tokens["owner"]))
    assert any(r["id"] == item["id"] for r in records.json()["data"])

    detail = client.get(f"/api/v1/records/{item['id']}", headers=auth(tokens["owner"]))
    assert detail.status_code == 200
    assert "previewUrl" not in detail.json()["data"]


def test_json_record_validation_and_permissions(client: TestClient, tokens: dict):
    bad_date = client.post(
        "/api/v1/records",
        json={"title": "报告", "recordDate": "10/21/2026"},
        headers=auth(tokens["owner"]),
    )
    assert bad_date.status_code == 422

    missing_title = client.post(
        "/api/v1/records",
        json={"title": "", "recordDate": "2026-10-21"},
        headers=auth(tokens["owner"]),
    )
    assert missing_title.status_code == 422

    guide = client.post(
        "/api/v1/records",
        json={"title": "报告", "recordDate": "2026-10-21"},
        headers=auth(tokens["guide"]),
    )
    assert guide.status_code == 403
