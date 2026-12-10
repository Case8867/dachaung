"""支付通道适配层。

- `MockChannel`：仅 development 使用，创建支付即视为可收款，回调由测试/本地脚本触发；
- `WechatPayChannel`：JSAPI 下单、验签、退款的接入点，**尚未实现**（缺少商户证书与
  APIv3 签名实现）。生产环境校验要求 `payment_channel=wechat`，因此上线前必须补齐，
  在此之前不得开启真实收款（手册附录 B）。
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

from app.core.config import get_settings
from app.core.responses import ApiError


class MockChannel:
    name = "mock"

    @staticmethod
    def sign(merchant_trade_no: str, trade_no: str, amount_cents: int, status: str) -> str:
        """对本地 Mock 支付回调做 HMAC 签名，防止客户端伪造金额/交易号/状态。"""
        secret = get_settings().record_signing_secret
        message = f"{merchant_trade_no}|{trade_no}|{int(amount_cents)}|{status}".encode()
        return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()

    def create_prepay(self, payment) -> dict:
        # 开发/测试用：返回带服务端签名的回调体，客户端回传后仍走验签/幂等/状态迁移。
        trade_no = "mocktrade-" + payment.id
        body = {
            "merchantTradeNo": payment.merchant_trade_no,
            "tradeNo": trade_no,
            "amountCents": payment.amount_cents,
            "status": "SUCCESS",
            "sign": self.sign(
                payment.merchant_trade_no, trade_no, payment.amount_cents, "SUCCESS"
            ),
        }
        return {"mock": True, "payParams": None, "mockCallback": body}

    def verify_callback(self, payload: dict) -> bool:
        # 生产环境绝不允许 mock 通道
        if get_settings().app_env == "production":
            return False
        merchant_trade_no = str(payload.get("merchantTradeNo") or "")
        trade_no = str(payload.get("tradeNo") or "")
        status = str(payload.get("status") or "SUCCESS").upper()
        try:
            amount_cents = int(payload.get("amountCents") or 0)
        except (TypeError, ValueError):
            return False
        signature = str(payload.get("sign") or "")
        if not merchant_trade_no or not trade_no or not signature:
            return False
        expected = self.sign(merchant_trade_no, trade_no, amount_cents, status)
        return hmac.compare_digest(signature, expected)

    def refund(self, payment, amount_cents: int) -> dict:
        # mock 通道同步确认；真实通道应返回"处理中"，并以退款通知/查询结果为准
        return {
            "ok": True,
            "status": "SUCCESS",
            "refundNo": "mockrefund_" + secrets.token_hex(6),
            "refundId": "mockrefundid_" + secrets.token_hex(6),
        }


class WechatPayChannel:
    name = "wechat"

    def __init__(self) -> None:
        settings = get_settings()
        if not (settings.wechat_pay_mch_id and settings.wechat_pay_api_v3_key):
            raise ApiError(503, "微信支付未配置")

    def create_prepay(self, payment) -> dict:
        raise ApiError(503, "微信支付接入尚未完成，请使用 mock 通道联调")

    def verify_callback(self, payload: dict) -> bool:
        raise ApiError(503, "微信支付回调验签尚未完成")

    def refund(self, payment, amount_cents: int) -> dict:
        raise ApiError(503, "微信支付退款尚未完成")


def get_channel():
    settings = get_settings()
    if settings.payment_channel == "wechat":
        return WechatPayChannel()
    return MockChannel()
