"""统一 LLM Provider 层（M7.2.8-C-1）。

唯一的上游模型调用入口：
- 两条业务链路（`/agent/reply` 与 AI 会话消息接口）都经此调用模型；
- 默认 `HttpProvider` 走现有 `AI_AGENT_URL` 网关协议（`{messages} -> {reply}`）；
- 未配置时 `DisabledProvider` 抛 `LLMError("AI 服务未配置")`；
- `stream()` 为 M7.2.8-C-4 预留，本阶段**未实现**（明确抛 `NotImplementedError`）。

工具编排（`handle_message` 等）已迁至 `services/ai_tools.py`，本层只负责模型调用。
"""

from __future__ import annotations

from typing import Iterator, Protocol

import httpx

from app.core.config import get_settings


class LLMError(RuntimeError):
    """统一的模型调用错误，由调用方（agent / ai_service）分类为具体 HTTP 错误。"""


class LLMProvider(Protocol):
    """Provider 基础接口。"""

    name: str

    def complete(self, messages: list[dict], *, timeout: float | None = None) -> str: ...

    def stream(self, messages: list[dict], *, timeout: float | None = None) -> Iterator[dict]: ...


class HttpProvider:
    """现有网关协议 Provider（`{messages} -> {reply}`）。C-3 将替换为 OpenAI 兼容。"""

    name = "http"

    def __init__(self, url: str, token: str, timeout: float):
        self.url = url
        self.token = token
        self.timeout = timeout

    def complete(self, messages: list[dict], *, timeout: float | None = None) -> str:
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        with httpx.Client(timeout=timeout or self.timeout) as client:
            response = client.post(self.url, json={"messages": messages}, headers=headers)
        if response.status_code >= 400:
            raise LLMError(f"AI 上游返回 {response.status_code}")
        data = response.json()
        reply = data.get("reply")
        if not isinstance(reply, str) or not reply.strip():
            raise LLMError("AI 上游未返回有效回复")
        return reply

    def stream(self, messages: list[dict], *, timeout: float | None = None) -> Iterator[dict]:
        raise NotImplementedError("流式输出将在 M7.2.8-C-4 实现")


class DisabledProvider:
    name = "none"

    def complete(self, messages: list[dict], *, timeout: float | None = None) -> str:
        raise LLMError("AI 服务未配置")

    def stream(self, messages: list[dict], *, timeout: float | None = None) -> Iterator[dict]:
        raise LLMError("AI 服务未配置")


def get_provider() -> LLMProvider:
    """按现有配置返回 Provider。未配置 URL 时返回 DisabledProvider（不产生外部请求）。"""
    settings = get_settings()
    if not settings.ai_agent_url:
        return DisabledProvider()
    return HttpProvider(
        settings.ai_agent_url, settings.ai_agent_token, settings.ai_upstream_timeout
    )


def complete_once(
    messages: list[dict], *, provider: LLMProvider | None = None, timeout: float | None = None
) -> str:
    """单次完整回复的唯一入口。异常（LLMError / httpx.TimeoutException）向上传播。"""
    return (provider or get_provider()).complete(messages, timeout=timeout)
