import io
import sys
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse

import segno
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.security import beijing_string, utcnow  # noqa: E402
from app.main import app  # noqa: E402

BASE = "http://testserver/api/v1"


def show(title: str, response) -> None:
    data = response.json()
    brief = data.get("data") if isinstance(data.get("data"), (dict, list)) else data
    if isinstance(brief, list) and brief and isinstance(brief[0], dict):
        brief = f"{len(brief)} 条，首条字段：{list(brief[0])[:6]}"
    print(f"[{response.status_code}] {title}: {str(brief)[:180]}")


def main() -> None:
    with TestClient(app) as client:
        show("健康检查", client.get(f"{BASE}/health"))

        owner_login = client.post(
            f"{BASE}/auth/login",
            json={
                "phone": "13800138000",
                "role": "user",
                "method": "password",
                "password": "Demo@12345",
            },
        )
        show("普通用户登录", owner_login)
        owner = {"Authorization": f"Bearer {owner_login.json()['data']['token']}"}

        guide_login = client.post(
            f"{BASE}/auth/login",
            json={
                "phone": "13700137000",
                "role": "guide",
                "method": "password",
                "password": "Demo@12345",
            },
        )
        show("陪诊师登录", guide_login)
        guide = {"Authorization": f"Bearer {guide_login.json()['data']['token']}"}

        show("医院目录", client.get(f"{BASE}/directory/hospitals?city=北京", headers=owner))
        show("可预约对象", client.get(f"{BASE}/patients", headers=owner))

        created = client.post(
            f"{BASE}/orders",
            json={
                "patientId": "self",
                "packageId": "pkg_normal",
                "hospitalId": "hospital_pumch_bj",
                "department": "心内科",
                "visitAt": beijing_string(utcnow() + timedelta(days=3)),
                "registrationStatus": "BOOKED",
                "meeting": {"type": "outpatient_lobby", "detail": "一层服务台"},
            },
            headers=owner,
        )
        show("创建预约", created)
        order_id = created.json()["data"]["id"]

        show("套餐与报价", client.get(f"{BASE}/packages", headers=owner))
        show("订单广场", client.get(f"{BASE}/orders/available", headers=guide))
        show("陪诊师接单", client.post(f"{BASE}/orders/{order_id}/accept", headers=guide))

        payment = client.post(f"{BASE}/orders/{order_id}/payments", headers=owner)
        show("创建支付", payment)
        payment_data = payment.json()["data"]
        show(
            "支付回调（mock 通道）",
            client.post(
                f"{BASE}/payments/callback/mock",
                json={
                    "merchantTradeNo": payment_data["merchantTradeNo"],
                    "tradeNo": "demo-trade-1",
                    "amountCents": payment_data["amountCents"],
                    "status": "SUCCESS",
                    "verified": True,
                },
            ),
        )
        show("支付状态", client.get(f"{BASE}/orders/{order_id}/payment-status", headers=owner))

        show(
            "修改见面地点",
            client.put(
                f"{BASE}/orders/{order_id}/meeting",
                json={"type": "custom", "detail": "门诊二楼电梯旁", "expectedRevision": 1},
                headers=owner,
            ),
        )
        show(
            "确认见面地点",
            client.post(
                f"{BASE}/orders/{order_id}/meeting/confirm",
                json={"expectedRevision": 2},
                headers=guide,
            ),
        )
        show("取联系电话", client.get(f"{BASE}/orders/{order_id}/contact", headers=owner))
        show(
            "发送消息",
            client.post(
                f"{BASE}/orders/{order_id}/chat",
                json={"content": "您好，门诊二楼见", "clientId": "demo-msg-1"},
                headers=owner,
            ),
        )
        show("人工聊天", client.get(f"{BASE}/orders/{order_id}/chat", headers=guide))
        show(
            "到院打卡（GPS）",
            client.post(
                f"{BASE}/orders/{order_id}/checkin",
                json={"latitude": 30.6919, "longitude": 111.2865, "accuracy": 18},
                headers=guide,
            ),
        )
        for title in ("开始陪诊", "完成交接"):
            show(
                f"服务节点：{title}",
                client.post(
                    f"{BASE}/orders/{order_id}/events",
                    json={"title": title, "latitude": 30.6919, "longitude": 111.2865, "accuracy": 18},
                    headers=guide,
                ),
            )
        show("升级差价报价", client.get(f"{BASE}/orders/{order_id}/upgrade", headers=owner))
        show(
            "用户确认完成",
            client.post(f"{BASE}/orders/{order_id}/completion-confirm", headers=owner),
        )
        show(
            "提交评价",
            client.post(
                f"{BASE}/orders/{order_id}/review",
                json={"rating": 4, "content": "服务很耐心"},
                headers=owner,
            ),
        )
        show("陪诊师评价汇总", client.get(f"{BASE}/guide/reviews", headers=guide))
        show("陪诊师收入", client.get(f"{BASE}/guide/income", headers=guide))

        buffer = io.BytesIO()
        segno.make("demo-record").save(buffer, kind="png", scale=1, border=0)
        uploaded = client.post(
            f"{BASE}/records/upload",
            files={"file": ("report.png", buffer.getvalue(), "image/png")},
            data={"title": "检验报告", "visitDate": "2026-11-20"},
            headers=owner,
        )
        show("病历上传", uploaded)
        show("病历列表", client.get(f"{BASE}/records", headers=owner))
        detail = client.get(f"{BASE}/records/{uploaded.json()['data']['id']}", headers=owner)
        show("病历详情", detail)
        preview = urlparse(detail.json()["data"]["previewUrl"])
        image = client.get(preview.path + "?" + preview.query)
        print(
            f"[{image.status_code}] 签名图片: {image.headers.get('content-type')}, "
            f"{len(image.content)} 字节, {image.headers.get('cache-control')}"
        )

        show(
            "创建提醒",
            client.post(
                f"{BASE}/reminders",
                json={
                    "title": "复诊前准备",
                    "content": "带好身份证和既往报告",
                    "remindAt": "2026-12-01 07:00",
                },
                headers=owner,
            ),
        )
        show("提醒列表", client.get(f"{BASE}/reminders", headers=owner))
        show("预留通知列表", client.get(f"{BASE}/messages", headers=owner))
        show(
            "AI 问答（未配置上游）",
            client.post(
                f"{BASE}/agent/reply",
                json={"messages": [{"role": "user", "content": "陪诊需要准备什么？"}]},
                headers=owner,
            ),
        )


if __name__ == "__main__":
    main()
