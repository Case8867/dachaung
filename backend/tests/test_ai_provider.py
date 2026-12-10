"""C-3：OpenAI 兼容协议、结构化错误、Mock 隔离与有限重试。"""

import httpx
import pytest

from app.core.config import AiRuntimeConfig, Settings
from app.services import llm


def cfg(**overrides) -> AiRuntimeConfig:
    base = dict(
        mode="openai",
        base_url="https://api.example.com/v1",
        model="gpt-test",
        api_key="sk-test-secret",
        timeout=5.0,
        max_retries=1,
    )
    base.update(overrides)
    return AiRuntimeConfig(**base)


def json_response(payload: dict, status: int = 200, headers: dict | None = None) -> httpx.Response:
    return httpx.Response(status, json=payload, headers=headers or {}, request=httpx.Request("POST", "https://api.example.com/v1/chat/completions"))


class Transport(httpx.BaseTransport):
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def chat_reply(content: str = "回复内容") -> dict:
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}


# --------------------------------------------------------------------------
# URL 与协议
# --------------------------------------------------------------------------


def test_completions_url_avoids_duplicate_v1_and_path():
    assert llm._completions_url("https://x/v1") == "https://x/v1/chat/completions"
    assert llm._completions_url("https://x/v1/") == "https://x/v1/chat/completions"
    assert (
        llm._completions_url("https://x/v1/chat/completions")
        == "https://x/v1/chat/completions"
    )


def test_openai_request_format_and_bearer():
    transport = Transport([json_response(chat_reply())])
    client = httpx.Client(transport=transport)
    provider = llm.OpenAiCompatProvider(cfg(), client=client)
    reply = provider.complete([{"role": "user", "content": "你好"}])
    assert reply == "回复内容"
    request = transport.requests[0]
    assert str(request.url) == "https://api.example.com/v1/chat/completions"
    assert request.headers["Authorization"] == "Bearer sk-test-secret"
    body = request.read().decode()
    assert '"model":"gpt-test"' in body.replace(" ", "")
    assert '"stream":false' in body.replace(" ", "")


def test_model_recorded_from_provider():
    transport = Transport([json_response(chat_reply())])
    provider = llm.OpenAiCompatProvider(cfg(), client=httpx.Client(transport=transport))
    assert provider.complete([{"role": "user", "content": "hi"}])
    assert provider.model == "gpt-test"


# --------------------------------------------------------------------------
# 解析与结构化错误
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload, code",
    [
        ({}, llm.EMPTY_REPLY),
        ({"choices": []}, llm.EMPTY_REPLY),
        ({"choices": [{"message": {"content": ""}}]}, llm.EMPTY_REPLY),
        ({"choices": ["bad"]}, llm.INVALID_RESPONSE),
        ({"choices": [{"finish_reason": "stop"}]}, llm.INVALID_RESPONSE),
    ],
)
def test_invalid_payloads_are_structured(payload, code):
    with pytest.raises(llm.AiCallError) as exc:
        llm._parse_chat_completions(json_response(payload))
    assert exc.value.code == code


def test_invalid_json_structured():
    response = httpx.Response(
        200,
        text="not-json",
        request=httpx.Request("POST", "https://api.example.com/v1/chat/completions"),
    )
    with pytest.raises(llm.AiCallError) as exc:
        llm._parse_chat_completions(response)
    assert exc.value.code == llm.INVALID_RESPONSE


@pytest.mark.parametrize(
    "status, code",
    [
        (401, llm.AUTHENTICATION_FAILED),
        (403, llm.AUTHENTICATION_FAILED),
        (429, llm.RATE_LIMITED),
        (500, llm.UPSTREAM_ERROR),
        (400, llm.INVALID_RESPONSE),
    ],
)
def test_status_code_mapping(status, code):
    assert llm._status_error(status).code == code


def test_timeout_and_network_normalized():
    assert llm.normalize_error(httpx.ReadTimeout("t")).code == llm.UPSTREAM_TIMEOUT
    assert llm.normalize_error(httpx.ConnectError("e")).code == llm.UPSTREAM_ERROR
    assert llm.normalize_error(ValueError("x")).code == llm.UPSTREAM_ERROR


# --------------------------------------------------------------------------
# 重试
# --------------------------------------------------------------------------


def test_retries_429_then_success(monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda _: None)
    transport = Transport(
        [json_response({"error": "slow"}, 429, {"Retry-After": "7"}), json_response(chat_reply("ok"))]
    )
    provider = llm.OpenAiCompatProvider(cfg(max_retries=1), client=httpx.Client(transport=transport))
    assert provider.complete([{"role": "user", "content": "hi"}]) == "ok"
    assert len(transport.requests) == 2


def test_auth_failure_not_retried():
    transport = Transport([json_response({"error": "bad key"}, 401)])
    provider = llm.OpenAiCompatProvider(cfg(), client=httpx.Client(transport=transport))
    with pytest.raises(llm.AiCallError) as exc:
        provider.complete([{"role": "user", "content": "hi"}])
    assert exc.value.code == llm.AUTHENTICATION_FAILED
    assert len(transport.requests) == 1


def test_retry_limited():
    transport = Transport([json_response({"error": "x"}, 500) for _ in range(5)])
    provider = llm.OpenAiCompatProvider(cfg(max_retries=2), client=httpx.Client(transport=transport))
    with pytest.raises(llm.AiCallError) as exc:
        provider.complete([{"role": "user", "content": "hi"}])
    assert exc.value.code == llm.UPSTREAM_ERROR
    assert len(transport.requests) == 3


def test_missing_config_no_network():
    transport = Transport([])
    provider = llm.OpenAiCompatProvider(cfg(model="", api_key=""), client=httpx.Client(transport=transport))
    with pytest.raises(llm.AiCallError) as exc:
        provider.complete([{"role": "user", "content": "hi"}])
    assert exc.value.code == llm.NOT_CONFIGURED
    assert transport.requests == []


# --------------------------------------------------------------------------
# Mock 隔离
# --------------------------------------------------------------------------


def test_off_provider_never_calls_network():
    transport = Transport([])
    provider = llm.OffProvider()
    with pytest.raises(llm.AiCallError) as exc:
        llm.complete_once([{"role": "user", "content": "hi"}], provider=provider)
    assert exc.value.code == llm.NOT_CONFIGURED
    assert transport.requests == []


def test_mock_reply_has_clear_source_and_predictable():
    provider = llm.MockProvider()
    first = provider.complete([{"role": "user", "content": "hi"}])
    second = provider.complete([{"role": "user", "content": "other"}])
    assert first == second
    assert first.startswith("[mock|provider_mode=mock]")
    assert provider.model == "mock"


def test_get_provider_mock_only_when_explicit(monkeypatch):
    monkeypatch.setattr(
        "app.services.llm.get_settings",
        lambda: Settings(ai_provider_mode="mock"),
    )
    assert isinstance(llm.get_provider(), llm.MockProvider)


def test_get_provider_off_default(monkeypatch):
    monkeypatch.setattr("app.services.llm.get_settings", lambda: Settings())
    assert isinstance(llm.get_provider(), llm.OffProvider)


def test_get_provider_openai_with_full_config(monkeypatch):
    monkeypatch.setattr(
        "app.services.llm.get_settings",
        lambda: Settings(
            ai_provider_mode="openai",
            ai_base_url="https://api.example.com/v1",
            ai_model="gpt-test",
            ai_api_key="sk-test",
        ),
    )
    provider = llm.get_provider()
    assert isinstance(provider, llm.OpenAiCompatProvider)
    assert provider.model == "gpt-test"


@pytest.mark.parametrize(
    "missing",
    ["ai_base_url", "ai_model", "ai_api_key"],
)
def test_get_provider_openai_missing_config_is_not_configured(monkeypatch, missing):
    values = dict(
        ai_provider_mode="openai",
        ai_base_url="https://api.example.com/v1",
        ai_model="gpt-test",
        ai_api_key="sk-test",
    )
    values[missing] = ""
    monkeypatch.setattr("app.services.llm.get_settings", lambda v=values: Settings(**v))
    provider = llm.get_provider()
    assert isinstance(provider, llm.OpenAiCompatProvider)
    with pytest.raises(llm.AiCallError) as exc:
        provider.complete([{"role": "user", "content": "hi"}])
    assert exc.value.code == llm.NOT_CONFIGURED


def test_get_provider_openai_legacy_vars_do_not_fallback(monkeypatch):
    monkeypatch.setattr(
        "app.services.llm.get_settings",
        lambda: Settings(
            ai_provider_mode="openai",
            ai_agent_url="https://legacy.example",
            ai_agent_token="sk-legacy",
        ),
    )
    provider = llm.get_provider()
    assert isinstance(provider, llm.OpenAiCompatProvider)
    assert not isinstance(provider, llm.LegacyGatewayProvider)
    with pytest.raises(llm.AiCallError) as exc:
        provider.complete([{"role": "user", "content": "hi"}])
    assert exc.value.code == llm.NOT_CONFIGURED


def test_get_provider_legacy_explicit(monkeypatch):
    monkeypatch.setattr(
        "app.services.llm.get_settings",
        lambda: Settings(
            ai_provider_mode="legacy",
            ai_agent_url="https://legacy.example",
            ai_agent_token="sk-legacy",
        ),
    )
    assert isinstance(llm.get_provider(), llm.LegacyGatewayProvider)


def test_get_provider_legacy_missing_config(monkeypatch):
    monkeypatch.setattr(
        "app.services.llm.get_settings", lambda: Settings(ai_provider_mode="legacy")
    )
    provider = llm.get_provider()
    assert isinstance(provider, llm.LegacyGatewayProvider)
    with pytest.raises(llm.AiCallError) as exc:
        provider.complete([{"role": "user", "content": "hi"}])
    assert exc.value.code == llm.NOT_CONFIGURED


# --------------------------------------------------------------------------
# 统一入口
# --------------------------------------------------------------------------


def test_complete_once_normalizes_custom_provider_error():
    class Bad:
        model = "bad"

        def complete(self, messages, *, timeout=None):
            raise httpx.ConnectError("boom")

    with pytest.raises(llm.AiCallError) as exc:
        llm.complete_once([{"role": "user", "content": "hi"}], provider=Bad())
    assert exc.value.code == llm.UPSTREAM_ERROR
