from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.services import wechat_auth


@pytest.fixture(autouse=True)
def _enable_debug_login(monkeypatch):
    """这些用例验证调试登录契约，显式开启开关（默认关闭见 test_debug_login_guard）。"""
    stub = SimpleNamespace(
        app_env="development",
        debug_login_enabled=True,
        session_ttl_seconds=7200,
        wechat_app_id="",
        wechat_app_secret="",
    )
    monkeypatch.setattr(wechat_auth, "get_settings", lambda: stub)


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_device_silent_login_creates_guest_with_frontend_contract(client: TestClient):
    """调试阶段 device 标识静默登录，返回前端 saveSession 需要的字段。"""
    r = client.post("/api/v1/auth/wechat", json={"code": "device:dev-device-001"})
    assert r.status_code == 200, r.text
    session = r.json()["data"]
    assert session["role"] == "user"
    assert set(session["user"]) >= {"id", "name", "maskedPhone", "phoneVerified"}
    assert session["user"]["phoneVerified"] is False

    # 同一设备再次静默登录，识别为同一账号，不重复创建
    again = client.post("/api/v1/auth/wechat", json={"code": "device:dev-device-001"})
    assert again.status_code == 200
    assert again.json()["data"]["user"]["id"] == session["user"]["id"]

    # token 可直接用于业务接口
    who = client.get("/api/v1/patients", headers=auth(session["token"]))
    assert who.status_code == 200, who.text


def test_device_login_rejects_empty_identifier(client: TestClient):
    r = client.post("/api/v1/auth/wechat", json={"code": "device:"})
    assert r.status_code == 422


def test_legacy_mock_login_still_returns_normalized_role(client: TestClient):
    r = client.post("/api/v1/auth/wechat", json={"code": "mock-guide"})
    assert r.status_code == 200, r.text
    session = r.json()["data"]
    assert session["role"] == "guide"
    assert set(session["user"]) >= {"id", "name", "maskedPhone", "phoneVerified"}
