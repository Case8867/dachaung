"""本地冒烟脚本：用静默登录跑一遍主要接口，打印状态码与数据摘要。

用法（在 backend 目录）：.venv/Scripts/python.exe scripts/verify_frontend.py
"""

import sys
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import SessionLocal  # noqa: E402
from app.core.security import new_id, utcnow  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Message, Order, OrderEvent  # noqa: E402

BASE = "http://testserver/api/v1"


def show(title: str, response) -> object:
    body = response.json()
    data = body.get("data") if isinstance(body, dict) else None
    brief = f"{len(data)} 条" if isinstance(data, list) else str(data)[:90]
    print(f"[{response.status_code}] {title}: code={body.get('code')} {brief}")
    return data


def seed_data(user_id: str) -> None:
    with SessionLocal() as db:
        if db.query(Message).count():
            return
        db.add(
            Message(
                id=new_id("msg"),
                recipient_id=user_id,
                title="陪诊订单已确认",
                content="陪诊师将为您提供服务",
                target="/pages/detail/index?id=seed-order-1",
            )
        )
        order = Order(
            id="seed-order-1",
            owner_id=user_id,
            patient_id=user_id,
            patient_name="本人",
            customer_name="王阿姨",
            hospital="北京协和医院",
            hospital_id="hospital_pumch_bj",
            department="心内科",
            city="北京市",
            visit_at=utcnow() + timedelta(days=3),
            budget_min=180,
            budget_max=260,
            service_items=["陪同挂号", "候诊陪同"],
            status="accepted",
            guide_id="guide_001",
            guide_name="周女士",
        )
        db.add(order)
        db.flush()
        db.add(
            OrderEvent(
                id=new_id("event"),
                order_id=order.id,
                title="陪诊师已接单",
                at=utcnow(),
                by_name="周女士",
            )
        )
        db.commit()


def main() -> None:
    with TestClient(app) as client:
        session = show(
            "用户静默登录",
            client.post(f"{BASE}/auth/wechat", json={"code": "device:verify-user"}),
        )
        if not session:
            raise SystemExit("登录失败，检查是否已执行 scripts/init_db.py")
        user = {"Authorization": f"Bearer {session['token']}"}
        seed_data(session["user"]["id"])

        guide_session = show(
            "陪诊师登录",
            client.post(f"{BASE}/auth/wechat", json={"code": "mock-guide"}),
        )
        guide = {"Authorization": f"Bearer {guide_session['token']}"}

        show("当前用户 /me", client.get(f"{BASE}/me", headers=user))
        show("可预约对象", client.get(f"{BASE}/patients", headers=user))
        show("订单列表", client.get(f"{BASE}/orders", headers=user))
        show("订单详情", client.get(f"{BASE}/orders/seed-order-1", headers=user))
        show("病历列表", client.get(f"{BASE}/records", headers=user))
        show("提醒列表", client.get(f"{BASE}/reminders", headers=user))
        show("站内消息", client.get(f"{BASE}/messages", headers=user))
        show("未读数", client.get(f"{BASE}/messages/unread-count", headers=user))

        created = show(
            "下单",
            client.post(
                f"{BASE}/orders",
                json={
                    "patientId": "self",
                    "packageId": "pkg_normal",
                    "hospitalId": "hospital_pumch_bj",
                    "department": "心内科",
                    "visitAt": (utcnow() + timedelta(days=5, hours=8)).strftime("%Y-%m-%d %H:%M"),
                    "registrationStatus": "BOOKED",
                },
                headers=user,
            ),
        )
        if created:
            show(
                "改期",
                client.put(
                    f"{BASE}/orders/{created['id']}/reschedule",
                    json={"visitAt": (utcnow() + timedelta(days=6, hours=8)).strftime("%Y-%m-%d %H:%M")},
                    headers=user,
                ),
            )
            show(
                "取消订单",
                client.post(
                    f"{BASE}/orders/{created['id']}/cancel", json={"reason": "用户取消"}, headers=user
                ),
            )

        show("套餐列表", client.get(f"{BASE}/packages", headers=user))

        show("抢单广场", client.get(f"{BASE}/orders/available", headers=guide))
        show("陪诊师资料", client.get(f"{BASE}/guide/profile", headers=guide))
        show("陪诊师收入", client.get(f"{BASE}/guide/income", headers=guide))
        show("陪诊师评价", client.get(f"{BASE}/guide/reviews", headers=guide))
        show("陪诊师订单", client.get(f"{BASE}/guide/orders", headers=guide))
        show("全部已读", client.post(f"{BASE}/messages/read-all", json={}, headers=user))
        show("退出", client.post(f"{BASE}/auth/logout", json={}, headers=user))


if __name__ == "__main__":
    main()
