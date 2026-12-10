"""AI 工具层：权限、只读、草稿不落单、未配置模型时的降级。"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.database import SessionLocal
from app.core.responses import ApiError
from app.models import Order
from app.services import ai_tools
from tests.support import BASE, auth, make_actors


def test_health_records_respect_patient_permission(client: TestClient):
    actors = make_actors(
        [("owner", "usr_ai_owner", "user"), ("stranger", "usr_ai_stranger", "user")]
    )
    with SessionLocal() as db:
        owner = db.get(__import__("app.models", fromlist=["User"]).User, "usr_ai_owner")
        records = ai_tools.get_health_records(db, owner, "self")
        assert isinstance(records, list)
        with pytest.raises(ApiError):
            stranger = db.get(__import__("app.models", fromlist=["User"]).User, "usr_ai_stranger")
            ai_tools.get_health_records(db, stranger, owner.id)


def test_appointment_draft_does_not_create_order(client: TestClient):
    actors = make_actors([("owner", "usr_ai_draft", "user")])
    with SessionLocal() as db:
        before = db.scalar(select(func.count(Order.id))) or 0
        draft = ai_tools.create_appointment_draft(
            {"hospitalId": "hospital_pumch_bj", "department": "内科", "visitDate": "2026-12-20"}
        )
        after = db.scalar(select(func.count(Order.id))) or 0
    assert draft["status"] == "DRAFT"
    assert draft["requiresUserConfirmation"] is True
    assert "orderId" not in draft
    assert before == after


def test_unknown_tool_is_rejected(client: TestClient):
    actors = make_actors([("owner", "usr_ai_tool", "user")])
    with SessionLocal() as db:
        user = db.get(__import__("app.models", fromlist=["User"]).User, "usr_ai_tool")
        with pytest.raises(ApiError):
            ai_tools.execute_tool(db, user, "delete_everything", {})


class FakeProvider:
    name = "fake"

    def __init__(self, decision):
        self.decision = decision
        self.seen_tools = None

    def complete(self, messages, tools):
        self.seen_tools = tools
        assert messages[0]["role"] == "system"
        return self.decision


def test_orchestrator_marks_draft_for_confirmation(client: TestClient):
    actors = make_actors([("owner", "usr_ai_orch", "user")])
    with SessionLocal() as db:
        user = db.get(__import__("app.models", fromlist=["User"]).User, "usr_ai_orch")
        provider = FakeProvider(
            {
                "tool": "create_appointment_draft",
                "arguments": {
                    "hospitalId": "hospital_pumch_bj",
                    "department": "内科",
                    "visitDate": "2026-12-20",
                },
            }
        )
        result = ai_tools.handle_message(db, user, "帮我约下周三内科", provider)
    assert result["requiresConfirmation"] is True
    assert result["result"]["draft"]["status"] == "DRAFT"
    assert any(tool["function"]["name"] == "create_appointment_draft" for tool in provider.seen_tools)


def test_default_provider_is_not_configured(client: TestClient):
    actors = make_actors([("owner", "usr_ai_default", "user")])
    with SessionLocal() as db:
        user = db.get(__import__("app.models", fromlist=["User"]).User, "usr_ai_default")
        with pytest.raises(ApiError) as exc:
            ai_tools.handle_message(db, user, "你好")
    assert exc.value.status_code == 503


def test_model_cannot_call_unlisted_tool(client: TestClient):
    actors = make_actors([("owner", "usr_ai_bad", "user")])
    with SessionLocal() as db:
        user = db.get(__import__("app.models", fromlist=["User"]).User, "usr_ai_bad")
        with pytest.raises(ApiError):
            ai_tools.handle_message(db, user, "帮我退款", FakeProvider({"tool": "refund_all", "arguments": {}}))
