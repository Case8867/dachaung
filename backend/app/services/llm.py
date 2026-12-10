"""统一 LLM 适配层（设计 + 可测试骨架，不接真实模型）。

约束：
- 默认 `NotConfiguredProvider`：没有配置供应商时不产生任何外部请求；
- 不向第三方发送真实健康数据：工具结果只在本地拼进回复，配置层需显式开启；
- 只允许 `ai_tools.TOOL_SPECS` 中的工具，未知工具直接拒绝；
- 预约只返回草稿，必须用户确认。
"""

from __future__ import annotations

from typing import Protocol

from sqlalchemy.orm import Session

from app.core.responses import ApiError
from app.models import User
from app.services import ai_tools

SYSTEM_PROMPT = (
    "你是安程医伴的就诊助手，只提供健康知识、就诊流程辅助与基于审核规则的提醒；"
    "不能诊断、不能改药、不能替用户下单或支付。涉及医院/科室只使用平台正式目录；"
    "需要预约时只能生成草稿并让用户确认。"
)


class LLMError(RuntimeError):
    pass


class LLMProvider(Protocol):
    name: str

    def complete(self, messages: list[dict], tools: list[dict]) -> dict: ...


class NotConfiguredProvider:
    name = "none"

    def complete(self, messages: list[dict], tools: list[dict]) -> dict:
        raise LLMError("未配置大模型供应商，AI 助手暂不可用")


def _tool_specs() -> list[dict]:
    return [
        {"type": "function", "function": {"name": spec["name"], "description": spec["description"], "parameters": spec["parameters"]}}
        for spec in ai_tools.TOOL_SPECS
    ]


def handle_message(
    db: Session,
    viewer: User,
    message: str,
    provider: LLMProvider | None = None,
    history: list[dict] | None = None,
) -> dict:
    """单轮对话：最多执行一个工具，返回回复与是否需用户确认。"""
    if not (message or "").strip():
        raise ApiError(422, "消息不能为空")
    engine = provider or NotConfiguredProvider()
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(history or [])
    messages.append({"role": "user", "content": message})
    try:
        decision = engine.complete(messages, _tool_specs())
    except LLMError as exc:
        raise ApiError(503, str(exc)) from exc

    tool_name = decision.get("tool")
    if not tool_name:
        return {"reply": decision.get("content", ""), "tool": None, "result": None, "requiresConfirmation": False}

    if tool_name not in {spec["name"] for spec in ai_tools.TOOL_SPECS}:
        raise ApiError(422, "模型请求了未授权的工具")

    result = ai_tools.execute_tool(db, viewer, tool_name, decision.get("arguments") or {})
    confirmation = tool_name == "create_appointment_draft"
    return {
        "reply": decision.get("content", ""),
        "tool": tool_name,
        "result": result,
        "requiresConfirmation": confirmation,
    }
