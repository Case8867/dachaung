"""统一 LLM Provider 层（M7.2.8-C-1/C-3/C-3.1/C-4/C-4.1）。

唯一的模型调用入口与错误分类来源：
- 四种模式由 `AI_PROVIDER_MODE` 显式决定：off / mock / openai / legacy；
- `legacy` 为旧网关 `{messages}->{'reply'}`，仅显式启用；openai 不隐式回落到它；
- `OpenAiCompatProvider` 实现标准 Chat Completions 文本调用与 SSE 流式增量读取
  （`Client.stream()` 逐 data 行解析 delta，C-4/C-4.1 已实现）；
- `MockProvider` 仅在非生产环境显式开启，回复带明确 mock 来源标识；
- 所有 Provider 把底层异常转成结构化 `AiCallError`，业务层只按 error code 映射；
- `stream_once()` 为流式统一入口，非流式仍走 `complete_once()`。

工具编排（`handle_message` 等）位于 `services/ai_tools.py`，本层只负责模型调用。
"""

from __future__ import annotations

import logging
import time
from typing import Iterator, Protocol

import httpx

from app.core.config import AiRuntimeConfig, get_settings, resolve_ai_config

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------
# 结构化错误
# --------------------------------------------------------------------------

NOT_CONFIGURED = "NOT_CONFIGURED"
AUTHENTICATION_FAILED = "AUTHENTICATION_FAILED"
RATE_LIMITED = "RATE_LIMITED"
UPSTREAM_TIMEOUT = "UPSTREAM_TIMEOUT"
UPSTREAM_ERROR = "UPSTREAM_ERROR"
EMPTY_REPLY = "EMPTY_REPLY"
INVALID_RESPONSE = "INVALID_RESPONSE"

# error code → (HTTP 状态码, 对外安全文案)
ERROR_HTTP: dict[str, tuple[int, str]] = {
    NOT_CONFIGURED: (503, "AI 服务暂未配置"),
    AUTHENTICATION_FAILED: (502, "AI 服务鉴权失败"),
    RATE_LIMITED: (429, "AI 服务繁忙，请稍后再试"),
    UPSTREAM_TIMEOUT: (504, "AI 服务超时，请稍后重试"),
    UPSTREAM_ERROR: (502, "AI 服务调用失败"),
    EMPTY_REPLY: (502, "AI 服务未返回有效回复"),
    INVALID_RESPONSE: (502, "AI 服务返回内容异常"),
}

# 仅这些错误适合有限重试（不重试鉴权失败、参数错误、空回复等永久错误）
RETRYABLE_CODES = frozenset({RATE_LIMITED, UPSTREAM_TIMEOUT, UPSTREAM_ERROR})

RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})


class AiCallError(RuntimeError):
    """结构化模型调用错误；对外文案由 code 决定，detail 仅用于服务端日志。

    普通类而非 frozen dataclass：异常在 contextlib/生成器退出时需要被设置
    `__traceback__`，frozen 会抛 FrozenInstanceError 掩盖真实错误码。
    """

    def __init__(self, code: str, detail: str = ""):
        self.code = code
        self.detail = detail
        super().__init__(ERROR_HTTP.get(code, (502, "AI 服务调用失败"))[1])

    def __str__(self) -> str:
        return ERROR_HTTP.get(self.code, (502, "AI 服务调用失败"))[1]


def error_http(code: str) -> tuple[int, str]:
    return ERROR_HTTP.get(code, ERROR_HTTP[UPSTREAM_ERROR])


def normalize_error(exc: Exception) -> AiCallError:
    """把任意底层异常归一到结构化错误（不保留上游原文到对外消息）。"""
    if isinstance(exc, AiCallError):
        return exc
    if isinstance(exc, httpx.TimeoutException):
        return AiCallError(UPSTREAM_TIMEOUT, detail=type(exc).__name__)
    if isinstance(exc, httpx.NetworkError):
        return AiCallError(UPSTREAM_ERROR, detail=type(exc).__name__)
    if isinstance(exc, httpx.HTTPStatusError):
        return _status_error(exc.response.status_code)
    if isinstance(exc, httpx.InvalidURL):
        return AiCallError(NOT_CONFIGURED, detail="invalid base_url")
    return AiCallError(UPSTREAM_ERROR, detail=type(exc).__name__)


def _status_error(status: int) -> AiCallError:
    if status in (401, 403):
        return AiCallError(AUTHENTICATION_FAILED, detail=f"upstream status {status}")
    if status == 429:
        return AiCallError(RATE_LIMITED, detail="upstream status 429")
    if status >= 500:
        return AiCallError(UPSTREAM_ERROR, detail=f"upstream status {status}")
    return AiCallError(INVALID_RESPONSE, detail=f"upstream status {status}")


def _retry_after_seconds(response: httpx.Response, cap: float = 5.0) -> float:
    """尊重 Retry-After（秒），上限 cap；非数字返回 0。"""
    raw = response.headers.get("Retry-After")
    try:
        seconds = float(raw) if raw else 0.0
    except ValueError:
        return 0.0
    return max(0.0, min(seconds, cap))


# --------------------------------------------------------------------------
# Provider 接口
# --------------------------------------------------------------------------


class LLMProvider(Protocol):
    name: str
    model: str

    def complete(self, messages: list[dict], *, timeout: float | None = None) -> str: ...

    def stream(self, messages: list[dict], *, timeout: float | None = None) -> Iterator[dict]: ...


class _BaseProvider:
    name = "base"
    model = ""

    def stream(self, messages: list[dict], *, timeout: float | None = None) -> Iterator[dict]:
        """默认以单次完整回复模拟为单条 delta（非真正流式）。"""
        content = self.complete(messages, timeout=timeout)
        if content:
            yield {"type": "delta", "content": content}


class StreamUnavailableError(AiCallError):
    """流式能力不可用（配置缺失/上游不支持）。"""


class OffProvider(_BaseProvider):
    name = "off"

    def complete(self, messages: list[dict], *, timeout: float | None = None) -> str:
        raise AiCallError(NOT_CONFIGURED, detail="AI_PROVIDER_MODE=off")


class MockProvider(_BaseProvider):
    name = "mock"
    model = "mock"

    def __init__(self, reply: str = "这是模拟回复，不代表真实模型输出。"):
        self.reply_text = reply

    def complete(self, messages: list[dict], *, timeout: float | None = None) -> str:
        # 固定、可预测；不模拟任何工具调用或健康资料读取结果
        return f"[mock|provider_mode=mock] {self.reply_text}"


class LegacyGatewayProvider(_BaseProvider):
    """旧自定义网关兼容（`{messages}->{'reply'}`）。

    仅当显式配置 `AI_PROVIDER_MODE=legacy` 时使用；openai 模式不再隐式回落至此。
    """

    name = "legacy"
    model = "legacy-gateway"

    def __init__(self, cfg: AiRuntimeConfig):
        self.cfg = cfg

    def complete(self, messages: list[dict], *, timeout: float | None = None) -> str:
        if not self.cfg.base_url:
            raise AiCallError(NOT_CONFIGURED, detail="AI_AGENT_URL missing")
        headers = {"Authorization": f"Bearer {self.cfg.api_key}"} if self.cfg.api_key else {}
        last: AiCallError | None = None
        for attempt in range(self.cfg.max_retries + 1):
            try:
                with httpx.Client(timeout=timeout or self.cfg.timeout) as client:
                    response = client.post(self.cfg.base_url, json={"messages": messages}, headers=headers)
                if response.status_code >= 400:
                    error = _status_error(response.status_code)
                    if error.code not in RETRYABLE_CODES or attempt >= self.cfg.max_retries:
                        raise error
                    last = error
                    time.sleep(_retry_after_seconds(response))
                    continue
                data = response.json()
                reply = data.get("reply") if isinstance(data, dict) else None
                if not isinstance(reply, str) or not reply.strip():
                    raise AiCallError(EMPTY_REPLY, detail="legacy gateway empty reply")
                return reply
            except AiCallError as exc:
                if exc.code not in RETRYABLE_CODES or attempt >= self.cfg.max_retries:
                    raise
                last = exc
                time.sleep(min(0.2 * (2**attempt), 1.0))
            except Exception as exc:  # noqa: BLE001
                normalized = normalize_error(exc)
                if normalized.code not in RETRYABLE_CODES or attempt >= self.cfg.max_retries:
                    raise normalized
                last = normalized
                time.sleep(min(0.2 * (2**attempt), 1.0))
        raise last or AiCallError(UPSTREAM_ERROR)


class OpenAiCompatProvider(_BaseProvider):
    name = "openai"
    model = ""

    def __init__(self, cfg: AiRuntimeConfig, client: httpx.Client | None = None):
        self.cfg = cfg
        self.model = cfg.model
        self._client = client
        self.url = _completions_url(cfg.base_url)

    def complete(self, messages: list[dict], *, timeout: float | None = None) -> str:
        if not self.cfg.base_url or not self.cfg.model or not self.cfg.api_key:
            raise AiCallError(NOT_CONFIGURED, detail="base_url/model/api_key missing")
        headers = {
            "Authorization": f"Bearer {self.cfg.api_key}",
            "Content-Type": "application/json",
        }
        payload = {"model": self.cfg.model, "messages": messages, "stream": False}
        last: AiCallError | None = None
        for attempt in range(self.cfg.max_retries + 1):
            try:
                if self._client is not None:
                    response = self._client.post(
                        self.url, json=payload, headers=headers, timeout=timeout or self.cfg.timeout
                    )
                else:
                    with httpx.Client(timeout=timeout or self.cfg.timeout) as client:
                        response = client.post(self.url, json=payload, headers=headers)
                if response.status_code >= 400:
                    error = _status_error(response.status_code)
                    if error.code not in RETRYABLE_CODES or attempt >= self.cfg.max_retries:
                        raise error
                    last = error
                    time.sleep(_retry_after_seconds(response))
                    continue
                reply = _parse_chat_completions(response)
                return reply
            except AiCallError as exc:
                if exc.code not in RETRYABLE_CODES or attempt >= self.cfg.max_retries:
                    raise
                last = exc
                time.sleep(min(0.2 * (2**attempt), 1.0))
            except Exception as exc:  # noqa: BLE001 - 归一到底层错误码
                normalized = normalize_error(exc)
                if normalized.code not in RETRYABLE_CODES or attempt >= self.cfg.max_retries:
                    raise normalized
                last = normalized
                time.sleep(min(0.2 * (2**attempt), 1.0))
        raise last or AiCallError(UPSTREAM_ERROR)

    def stream(self, messages: list[dict], *, timeout: float | None = None) -> Iterator[dict]:
        """真正的 HTTP 增量 SSE：Client.stream() 在数据到达时逐行解析。

        上下文管理器保证响应体与连接在任何退出路径（正常结束/异常/生成器关闭）
        都被关闭；错误统一为 AiCallError，不泄漏请求头或用户正文。
        """
        if not self.cfg.base_url or not self.cfg.model or not self.cfg.api_key:
            raise AiCallError(NOT_CONFIGURED, detail="base_url/model/api_key missing")
        headers = {
            "Authorization": f"Bearer {self.cfg.api_key}",
            "Content-Type": "application/json",
        }
        payload = {"model": self.cfg.model, "messages": messages, "stream": True}
        per_request_timeout = timeout or self.cfg.timeout
        try:
            if self._client is not None:
                with self._client.stream(
                    "POST", self.url, json=payload, headers=headers, timeout=per_request_timeout
                ) as response:
                    if response.status_code >= 400:
                        raise _status_error(response.status_code)
                    yield from _iter_sse_deltas(response)
            else:
                with httpx.Client(timeout=per_request_timeout) as client:
                    with client.stream("POST", self.url, json=payload, headers=headers) as response:
                        if response.status_code >= 400:
                            raise _status_error(response.status_code)
                        yield from _iter_sse_deltas(response)
        except AiCallError:
            raise
        except Exception as exc:  # noqa: BLE001 - 归一到底层错误码
            normalized = normalize_error(exc)
            raise normalized


def _iter_sse_deltas(response: httpx.Response) -> Iterator[dict]:
    """解析 SSE `data:` 行；忽略 [DONE] 与非 content delta。"""
    for line in response.iter_lines():
        if not line or line.startswith(":"):
            continue
        if not line.startswith("data:"):
            continue
        raw = line[5:].strip()
        if not raw or raw == "[DONE]":
            continue
        try:
            import json

            data = json.loads(raw)
        except Exception as exc:  # noqa: BLE001
            raise AiCallError(INVALID_RESPONSE, detail="invalid sse json")
        if not isinstance(data, dict):
            raise AiCallError(INVALID_RESPONSE, detail="sse payload not object")
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            continue
        first = choices[0]
        if not isinstance(first, dict):
            continue
        delta = first.get("delta")
        if not isinstance(delta, dict):
            continue
        content = delta.get("content")
        if isinstance(content, str) and content:
            yield {"type": "delta", "content": content}


def _completions_url(base_url: str) -> str:
    """拼接 Chat Completions 地址，避免 /v1 或 /chat/completions 重复。"""
    url = (base_url or "").strip().rstrip("/")
    if not url:
        return ""
    if url.endswith("/chat/completions"):
        return url
    return url + "/chat/completions"


def _parse_chat_completions(response: httpx.Response) -> str:
    """解析标准 OpenAI Chat Completions 文本回复；异常数据结构归一为结构化错误。"""
    try:
        data = response.json()
    except Exception as exc:  # noqa: BLE001
        raise AiCallError(INVALID_RESPONSE, detail="invalid json")
    if not isinstance(data, dict):
        raise AiCallError(INVALID_RESPONSE, detail="response not object")
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise AiCallError(EMPTY_REPLY, detail="empty choices")
    first = choices[0]
    if not isinstance(first, dict):
        raise AiCallError(INVALID_RESPONSE, detail="choice not object")
    message = first.get("message")
    if not isinstance(message, dict):
        raise AiCallError(INVALID_RESPONSE, detail="message missing")
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise AiCallError(EMPTY_REPLY, detail="empty content")
    return content


# --------------------------------------------------------------------------
# 工厂与统一入口
# --------------------------------------------------------------------------


def get_provider() -> LLMProvider:
    """按显式模式返回 Provider；配置错误不静默回退 Mock 或旧 Provider。"""
    settings = get_settings()
    cfg = resolve_ai_config(settings)
    if cfg.mode == "off":
        return OffProvider()
    if cfg.mode == "mock":
        if settings.app_env == "production":
            # 防御性兜底：正常由 Settings validator 在启动阶段拦截
            return OffProvider()
        return MockProvider()
    if cfg.mode == "openai":
        # C-3.1：新配置不完整时不回落旧网关，也不启用 mock；由 Provider 抛 NOT_CONFIGURED
        return OpenAiCompatProvider(cfg)
    if cfg.mode == "legacy":
        # 仅显式 legacy 模式使用旧网关配置
        return LegacyGatewayProvider(cfg)
    # 模式已被 Settings 校验约束，此处仅兜底
    return OffProvider()


def complete_once(
    messages: list[dict], *, provider: LLMProvider | None = None, timeout: float | None = None
) -> str:
    """单次完整回复的唯一入口：统一返回 str，失败抛结构化 AiCallError。"""
    engine = provider or get_provider()
    try:
        return engine.complete(messages, timeout=timeout)
    except AiCallError:
        raise
    except Exception as exc:  # noqa: BLE001 - 兼容测试替身/自定义 Provider
        raise normalize_error(exc)


def stream_once(
    messages: list[dict], *, provider: LLMProvider | None = None, timeout: float | None = None
) -> Iterator[dict]:
    """流式回复的统一入口：产出 `{"type":"delta","content":...}`；错误结构化。"""
    engine = provider or get_provider()
    try:
        yield from engine.stream(messages, timeout=timeout)
    except AiCallError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise normalize_error(exc)
