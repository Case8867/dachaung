"""支付通道适配层。

- `MockChannel`：仅 development 使用，创建支付即视为可收款，回调由测试/本地脚本触发；
- `WechatPayChannel`：JSAPI 下单、验签、退款的接入点，**尚未实现**（缺少商户证书与
  APIv3 签名实现）。生产环境校验要求 `payment_channel=wechat`，因此上线前必须补齐，
  在此之前不得开启真实收款（手册附录 B）。
"""

from __future__ import annotations

import secrets

from app.core.config import get_settings
from app.core.responses import ApiError


class MockChannel:
    name = "mock"

    def create_prepay(self, payment) -> dict:
        # 开发/测试用：返回一个可直接提交的回调体，客户端调起"支付"后回传，
        # 服务端仍然按真实回调流程验金额、幂等并迁移订单状态。
        return {
            "mock": True,
            "payParams": None,
            "mockCallback": {
                "merchantTradeNo": payment.merchant_trade_no,
                "tradeNo": "mocktrade-" + payment.id,
                "amountCents": payment.amount_cents,
                "status": "SUCCESS",
                "verified": True,
            },
        }

    def verify_callback(self, payload: dict) -> bool:
        return bool(payload.get("verified", True))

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
