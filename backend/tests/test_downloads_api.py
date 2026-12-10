"""下载令牌：身份/归属/授权校验与撤销即时生效。"""

import io
from datetime import timedelta

import segno
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import utcnow
from app.models import DownloadToken
from tests.support import BASE, auth, make_actors

PNG = None


def png_bytes(tag: str = "record") -> bytes:
    buffer = io.BytesIO()
    segno.make(tag).save(buffer, kind="png", scale=1, border=0)
    return buffer.getvalue()


def upload(client: TestClient, token: str, tag: str = "report") -> dict:
    response = client.post(
        f"{BASE}/records/upload",
        files={"file": (tag + ".png", png_bytes(tag), "image/png")},
        data={"title": "检验报告", "visitDate": "2026-10-21"},
        headers=auth(token),
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def preview_url(client: TestClient, token: str, record_id: str) -> str:
    detail = client.get(f"{BASE}/records/{record_id}", headers=auth(token))
    assert detail.status_code == 200, detail.text
    return detail.json()["data"]["previewUrl"]


def test_owner_can_download_and_token_is_bound(client: TestClient):
    actors = make_actors(
        [("owner", "usr_dl_owner", "user"), ("stranger", "usr_dl_stranger", "user")]
    )
    record = upload(client, actors["owner"])
    url = preview_url(client, actors["owner"], record["id"])
    path, query = url.split("?", 1)

    image = client.get(f"{path}?{query}")
    assert image.status_code == 200
    assert image.content == png_bytes("report")

    # 令牌只能用于签发给它的那个文件
    assert client.get(f"{path}x?{query}").status_code == 403
    # 令牌故意篡改
    assert client.get(path + "?token=forged").status_code == 403


def test_expired_token_is_rejected(client: TestClient):
    actors = make_actors([("owner", "usr_dl_exp", "user")])
    record = upload(client, actors["owner"], "expire")
    url = preview_url(client, actors["owner"], record["id"])
    path, query = url.split("?", 1)
    token_value = query.split("=", 1)[1]

    with SessionLocal() as db:
        token = db.query(DownloadToken).filter_by(token=token_value).one()
        token.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()

    assert client.get(f"{path}?{query}").status_code == 403


def test_revoked_record_grant_blocks_download(client: TestClient):
    from app.models import Binding

    actors = make_actors(
        [
            ("owner", "usr_dl_owner2", "user"),
            ("family", "usr_dl_family", "user"),
        ]
    )
    with SessionLocal() as db:
        db.add(
            Binding(
                id="binding_dl_1",
                requester_id="usr_dl_owner2",
                target_id="usr_dl_family",
                state="active",
            )
        )
        db.commit()

    record = upload(client, actors["owner"], "shared")
    grant = client.post(
        f"{BASE}/records/{record['id']}/grants",
        json={"recipientId": "usr_dl_family", "expiresInDays": 1},
        headers=auth(actors["owner"]),
    )
    assert grant.status_code == 200, grant.text
    grant_id = grant.json()["data"]["id"]

    url = preview_url(client, actors["family"], record["id"])
    path, query = url.split("?", 1)
    assert client.get(f"{path}?{query}").status_code == 200

    revoked = client.post(
        f"{BASE}/grants/{grant_id}/revoke", headers=auth(actors["owner"])
    )
    assert revoked.status_code == 200, revoked.text

    # 已签发的令牌在撤销后立刻失效（下载时二次校验）
    assert client.get(f"{path}?{query}").status_code == 403


def test_stranger_cannot_get_record_detail(client: TestClient):
    actors = make_actors(
        [("owner", "usr_dl_owner3", "user"), ("stranger", "usr_dl_stranger3", "user")]
    )
    record = upload(client, actors["owner"], "private")
    response = client.get(f"{BASE}/records/{record['id']}", headers=auth(actors["stranger"]))
    assert response.status_code == 404
