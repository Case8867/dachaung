"""M7.2.5-C：调试登录后门的隔离。"""

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.responses import ApiError
from app.services import wechat_auth


def test_device_and_mock_guide_login_disabled_by_default(client: TestClient):
    # 测试环境未开启 DEBUG_LOGIN_ENABLED：任意 device / mock-guide 都应被拒绝
    for code in ("device:any-machine", "mock-guide"):
        resp = client.post("/api/v1/auth/wechat", json={"code": code})
        assert resp.status_code == 403, f"{code} -> {resp.text}"


class _Settings:
    def __init__(self, env: str, debug: bool) -> None:
        self.app_env = env
        self.debug_login_enabled = debug
        self.session_ttl_seconds = 7200


def test_debug_login_allowed_only_when_explicitly_enabled(monkeypatch):
    monkeypatch.setattr(
        wechat_auth, "get_settings", lambda: _Settings("development", True)
    )
    with SessionLocal() as db:
        session = wechat_auth.wechat_login(db, "device:unit-test-box")
    assert session.token
    assert session.role == "user"


def test_debug_login_rejected_in_production(monkeypatch):
    monkeypatch.setattr(
        wechat_auth, "get_settings", lambda: _Settings("production", True)
    )
    with SessionLocal() as db:
        with pytest.raises(ApiError) as exc:
            wechat_auth.wechat_login(db, "device:unit-test-box")
    assert exc.value.status_code == 403
