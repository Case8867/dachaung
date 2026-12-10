from typing import Protocol

import httpx

from app.core.config import get_settings

SYSTEM_PROMPT = (
    "你是安程医伴小程序的就医流程助手，面向老年用户及家属。"
    "只回答陪诊预约流程、医院科室浏览、需要携带的材料、就医常识等参考性问题。"
    "不得进行疾病诊断、病因判断、用药或剂量建议、化验单或影像结果分析，"
    "不假扮医生，不声称已经帮助用户下单、绑定账号或发送消息。"
    "遇到胸痛、呼吸困难、意识改变、大出血等急症信号，直接建议拨打 120 或就近急诊。"
    "用简洁清楚的中文短段落回答，不使用 Markdown 或 HTML 标记。"
)


class AiProvider(Protocol):
    def reply(self, messages: list[dict]) -> str: ...


class HttpAiProvider:
    def __init__(self, url: str, token: str, timeout: float):
        self.url = url
        self.token = token
        self.timeout = timeout

    def reply(self, messages: list[dict]) -> str:
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        with httpx.Client(timeout=self.timeout) as client:
            response = client.post(self.url, json={"messages": messages}, headers=headers)
        if response.status_code >= 400:
            raise RuntimeError(f"AI 上游返回 {response.status_code}")
        data = response.json()
        reply = data.get("reply")
        if not isinstance(reply, str) or not reply.strip():
            raise RuntimeError("AI 上游未返回有效回复")
        return reply


class DisabledAiProvider:
    def reply(self, messages: list[dict]) -> str:
        raise RuntimeError("AI 服务未配置")


def get_ai_provider() -> AiProvider:
    settings = get_settings()
    if not settings.ai_agent_url:
        return DisabledAiProvider()
    return HttpAiProvider(
        settings.ai_agent_url, settings.ai_agent_token, settings.ai_upstream_timeout
    )
