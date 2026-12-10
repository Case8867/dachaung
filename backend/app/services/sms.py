import logging
from typing import Protocol

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class SmsProvider(Protocol):
    def send(self, phone: str, code: str, purpose: str) -> None: ...


class ConsoleSmsProvider:
    def send(self, phone: str, code: str, purpose: str) -> None:
        logger.warning("DEV-ONLY SMS code for %s purpose=%s: %s", phone[-4:], purpose, code)


class HttpSmsProvider:
    def __init__(self, url: str, token: str, sender: str):
        self.url = url
        self.token = token
        self.sender = sender

    def send(self, phone: str, code: str, purpose: str) -> None:
        payload = {"phone": phone, "code": code, "purpose": purpose, "sender": self.sender}
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        with httpx.Client(timeout=5.0) as client:
            response = client.post(self.url, json=payload, headers=headers)
        if response.status_code >= 400:
            raise RuntimeError(f"短信上游返回 {response.status_code}")


class DisabledSmsProvider:
    def send(self, phone: str, code: str, purpose: str) -> None:
        raise RuntimeError("短信服务未配置")


def get_sms_provider() -> SmsProvider:
    settings = get_settings()
    if settings.sms_provider == "console":
        return ConsoleSmsProvider()
    if settings.sms_provider == "http":
        if not settings.sms_http_url:
            return DisabledSmsProvider()
        return HttpSmsProvider(settings.sms_http_url, settings.sms_http_token, settings.sms_sender_name)
    return DisabledSmsProvider()
