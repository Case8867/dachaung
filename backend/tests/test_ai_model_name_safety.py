"""C-3.1.1：模型标识严格白名单校验。"""

import pytest

from app.services.ai_service import _safe_model_text


@pytest.mark.parametrize(
    "raw",
    [
        "gpt-4o",
        "qwen-plus",
        "deepseek-chat",
        "provider/model-v1",
        "model_2026.12",
    ],
)
def test_valid_model_names_preserved(raw):
    assert _safe_model_text(raw) == raw


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "a" * 65,
        "gpt model",
        "患者健康资料正文",
        "Bearer sk-secret",
        "gpt-model sk-secret",
        "https://internal.example/v1",
        "sk-secret-value",
        "gpt-4o\nhealth-data",
        "model\tsecret",
        12345,
        None,
        ["gpt-4o"],
        "-leading-model",
        "/leading/model",
        "trailing:",
        "model..name",
        "model//name",
    ],
)
def test_invalid_model_names_rejected(raw):
    assert _safe_model_text(raw) == ""


def test_strip_outer_whitespace_then_validate():
    assert _safe_model_text("  gpt-4o  ") == "gpt-4o"


def test_never_raises():
    for raw in (None, 0, 3.14, b"gpt-4o", {"model": "gpt-4o"}, object()):
        assert _safe_model_text(raw) == ""
