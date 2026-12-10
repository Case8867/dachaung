import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.core.database import SessionLocal, engine  # noqa: E402
from app.core.security import (  # noqa: E402
    hash_password,
    mask_phone,
    new_id,
    normalize_cn_phone,
    phone_lookup_key,
    utcnow,
)
from app.models import (  # noqa: E402
    Base,
    Binding,
    ChatMessage,
    MedicalRecord,
    Order,
    OrderEvent,
    PasswordCredential,
    ProviderSettlement,
    Reminder,
    Review,
    User,
)
from app.core.responses import ApiError  # noqa: E402
from app.services.catalog_seed import import_directory, load_directory  # noqa: E402
from app.services.pricing import (  # noqa: E402
    active_commission,
    ensure_packages,
    quote,
    set_commission,
    set_price,
)

DEMO_PASSWORD = "Demo@12345"


def _user(db, user_id: str, name: str, role: str, phone: str, guide_id: str = "", review_status: str = "") -> User:
    normalized = normalize_cn_phone(phone)
    settings = get_settings()
    user = User(
        id=user_id,
        name=name,
        role=role,
        guide_id=guide_id or None,
        review_status=review_status,
        phone_hmac=phone_lookup_key(normalized, settings.phone_lookup_secret),
        phone_number=normalized,
        masked_phone=mask_phone(normalized),
        phone_verified=True,
        verified_at=utcnow(),
    )
    db.add(user)
    db.flush()
    db.add(PasswordCredential(user_id=user.id, password_hash=hash_password(DEMO_PASSWORD)))
    return user


def _event(db, order: Order, title: str, actor: str, minutes: int = 0) -> None:
    db.add(
        OrderEvent(
            id=new_id("event"),
            order_id=order.id,
            title=title,
            at=utcnow() + timedelta(minutes=minutes),
            by_name=actor,
        )
    )


def main() -> None:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    settings = get_settings()
    with SessionLocal() as db:
        import_directory(db, load_directory())
        owner = _user(db, "usr_demo_owner", "李女士", "user", "13800138000")
        family = _user(db, "usr_demo_family", "王女士", "user", "13900139000")
        guide1 = _user(
            db, "usr_guide_001", "周女士", "guide", "13700137000", "guide_001", "approved"
        )
        guide2 = _user(
            db, "usr_guide_002", "陈先生", "guide", "13600136000", "guide_002", "approved"
        )
        _user(
            db,
            "usr_guide_pending",
            "待审核陪诊师",
            "guide",
            "13500135000",
            "guide_pending_001",
            "pending",
        )

        db.add(
            Binding(
                id=new_id("binding"),
                requester_id=owner.id,
                target_id=family.id,
                state="active",
                created_at=utcnow() - timedelta(days=3),
                updated_at=utcnow() - timedelta(days=3),
            )
        )

        # 套餐价格与抽成属于【待配置】项：这里写入的是**演示参数**，不代表正式定价
        ensure_packages(db)
        try:
            demo_quote = quote(db, "pkg_normal")
        except ApiError:
            set_price(db, "normal", 19900)
            set_price(db, "full", 39900)
            demo_quote = quote(db, "pkg_normal")
        if active_commission(db) is None:
            set_commission(db, 1200)
            print("提示：已写入演示抽成 12%，正式比例需按业务评审配置")

        base_order = dict(
            owner_id=owner.id,
            patient_id=owner.id,
            patient_name="本人",
            customer_name=owner.name,
            hospital_id="hospital_pumch_bj",
            hospital="北京协和医院",
            city="北京市",
            department="心内科",
            doctor_id="doctor_bj_001",
            doctor_name="张明远",
            visit_at=utcnow() + timedelta(days=5),
            expected_meet_time=utcnow() + timedelta(days=5),
            package_id=demo_quote["packageId"],
            package_version_id=demo_quote["versionId"],
            amount_cents=demo_quote["priceCents"],
            budget_min=demo_quote["priceCents"] // 100,
            budget_max=demo_quote["priceCents"] // 100,
            payment_status="PAID",
            service_items=demo_quote["content"],
            notes="需要轮椅协助",
        )

        completed = Order(
            id=new_id("order"),
            guide_id="guide_001",
            guide_name=guide1.name,
            status="COMPLETED",
            settlement_status="SETTLEMENT_INITIATED",
            paid_at=utcnow() - timedelta(days=2),
            accept_at=utcnow() - timedelta(days=2),
            completed_at=utcnow() - timedelta(days=1),
            meeting={
                "type": "outpatient_lobby",
                "detail": "一层服务台旁",
                "revision": 1,
                "confirmedBy": ["user", "guide"],
                "updatedBy": "user",
            },
            **base_order,
        )
        db.add(completed)
        db.flush()
        _event(db, completed, "已发送陪诊预约", owner.name, -120)
        _event(db, completed, "陪诊师已确认预约", guide1.name, -110)
        _event(db, completed, "陪诊师已到达医院", guide1.name, -60)
        _event(db, completed, "陪诊服务已开始", guide1.name, -50)
        _event(db, completed, "陪诊师已提交服务完成记录", guide1.name, -10)
        db.add(
            ProviderSettlement(
                id=new_id("settle"),
                order_id=completed.id,
                provider_id="guide_001",
                gross_cents=demo_quote["priceCents"],
                commission_cents=demo_quote["priceCents"] * 1200 // 10000,
                net_cents=demo_quote["priceCents"] - demo_quote["priceCents"] * 1200 // 10000,
                status="INITIATED",
            )
        )
        db.add(
            Review(
                id=new_id("review"),
                order_id=completed.id,
                rating=5,
                content="准时到达，熟悉就诊流程",
                created_at=utcnow() - timedelta(days=1),
            )
        )
        db.add_all(
            [
                ChatMessage(
                    id=new_id("msg"),
                    order_id=completed.id,
                    sender_id=owner.id,
                    sender_name=owner.name,
                    client_id="seed-msg-1",
                    content="您好，请问在哪里见面？",
                    created_at=utcnow() - timedelta(days=2),
                ),
                ChatMessage(
                    id=new_id("msg"),
                    order_id=completed.id,
                    sender_id=guide1.id,
                    sender_name=guide1.name,
                    client_id="seed-msg-2",
                    content="门诊一层服务台旁见",
                    created_at=utcnow() - timedelta(days=2) + timedelta(minutes=2),
                ),
            ]
        )

        accepted = Order(
            id=new_id("order"),
            guide_id="guide_001",
            guide_name=guide1.name,
            status="WAIT_SERVICE",
            accept_at=utcnow() - timedelta(hours=1),
            pay_deadline_at=utcnow() + timedelta(hours=1),
            paid_at=utcnow() - timedelta(minutes=30),
            meeting={
                "type": "main_entrance",
                "detail": "医院正门",
                "revision": 1,
                "confirmedBy": ["user"],
                "updatedBy": "user",
            },
            visit_at=utcnow() + timedelta(days=7),
            expected_meet_time=utcnow() + timedelta(days=7),
            **{
                key: value
                for key, value in base_order.items()
                if key not in ("visit_at", "expected_meet_time")
            },
        )
        db.add(accepted)
        db.flush()
        _event(db, accepted, "已发送陪诊预约", owner.name, -30)
        _event(db, accepted, "陪诊师已确认预约", guide1.name, -20)

        public = Order(
            id=new_id("order"),
            guide_id="",
            guide_name="",
            status="WAIT_PROVIDER",
            payment_status="UNPAID",
            meeting={"type": "outpatient_lobby", "detail": "", "revision": 1, "confirmedBy": ["user"], "updatedBy": "user"},
            visit_at=utcnow() + timedelta(days=9),
            expected_meet_time=utcnow() + timedelta(days=9),
            **{
                key: value
                for key, value in base_order.items()
                if key not in ("visit_at", "expected_meet_time", "payment_status")
            },
        )
        db.add(public)
        db.flush()
        _event(db, public, "已发送陪诊预约", owner.name, -5)

        db.add_all(
            [
                Reminder(
                    id=new_id("rem"),
                    owner_id=owner.id,
                    title="复诊前准备",
                    content="带好身份证、医保卡与既往检查报告",
                    remind_at=utcnow() + timedelta(days=4),
                    done=False,
                ),
                Reminder(
                    id=new_id("rem"),
                    owner_id=owner.id,
                    title="按医嘱用药",
                    content="按医生嘱咐的时间和剂量服药",
                    remind_at=utcnow() + timedelta(days=1),
                    done=True,
                ),
            ]
        )

        directory = settings.record_storage_dir
        directory.mkdir(parents=True, exist_ok=True)
        storage_key = new_id("rec") + ".png"
        png = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01"
            b"\r\n\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        (directory / storage_key).write_bytes(png)
        db.add(
            MedicalRecord(
                id=new_id("record"),
                owner_id=owner.id,
                title="检验报告",
                hospital="",
                patient_name=owner.name,
                record_date=(utcnow() + timedelta(hours=8) - timedelta(days=3)).date(),
                storage_key=storage_key,
                content_type="image/png",
                file_size=len(png),
            )
        )
        db.commit()
        print("演示数据已生成")
        print(f"普通用户：{owner.name} {owner.phone_number} / {DEMO_PASSWORD}")
        print(f"家属账号：{family.name} {family.phone_number} / {DEMO_PASSWORD}")
        print(f"陪诊师：{guide1.name} {guide1.phone_number} / {DEMO_PASSWORD}（已审核）")
        print(f"陪诊师：{guide2.name} {guide2.phone_number} / {DEMO_PASSWORD}（已审核）")
        print(f"陪诊师：待审核 13500135000 / {DEMO_PASSWORD}")
        print("示例订单：1 笔已完成、1 笔已接单、1 笔待接单")


if __name__ == "__main__":
    main()
