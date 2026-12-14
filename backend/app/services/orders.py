"""订单：创建、接单、改期、取消、履约节点、完成确认、评价。

状态以 `app/core/states.py` 的九态为准；所有状态迁移都是"带旧状态条件的原子更新"，
并发下只有第一个事务成功（手册 §21.2）。
"""

from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import permissions, states
from app.core.config import get_settings
from app.core.responses import ApiError
from app.core.ratelimit import check_rate
from app.core.security import new_id, utcnow
from app.core.timeutil import parse_local_datetime, require_future
from app.models import Order, OrderEvent, OrderVersion, Review, User
from app.models import payment as pay
from app.models.payment import ASSIGNMENT_DIRECT, ASSIGNMENT_POOL, ProviderAssignment
from app.services.directory import (
    get_branch,
    get_doctor,
    get_guide,
    get_hospital,
    list_departments,
    serialize_guide,
)
from app.services.patients import require_patient
from app.services.pricing import quote
from app.core.locks import provider_lock
from app.services.provider import optional_approved_guide, require_accept_eligible
from app.services.order_state import transition, try_transition

EVENT_TITLES = {
    "到达医院": "陪诊师已到达医院",
    "开始陪诊": "陪诊服务已开始",
    "添加服务节点": "陪诊师记录服务节点",
    "完成交接": "陪诊师已提交服务完成记录",
}


def parse_visit_at(value: str) -> datetime:
    return require_future(parse_local_datetime(value))


def _guide_for_user(db: Session, viewer: User) -> dict | None:
    guide = optional_approved_guide(db, viewer)
    return serialize_guide(guide) if guide else None


def _guide_in_scope(guide: dict, hospital_id: str, city: str) -> bool:
    return guide.get("city") == city and hospital_id in guide.get("hospitalIds", [])


def add_order_event(
    db: Session,
    order: Order,
    title: str,
    actor_name: str = "",
    *,
    event_type: str = "",
    actor_id: str = "",
    source: str = "user",
    payload: dict | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    accuracy: float | None = None,
    abnormal_reason: str = "",
) -> OrderEvent:
    event = OrderEvent(
        id=new_id("event"),
        order_id=order.id,
        title=title,
        at=utcnow(),
        by_name=actor_name,
        event_type=event_type,
        actor_id=actor_id,
        source=source,
        latitude=latitude,
        longitude=longitude,
        accuracy=accuracy,
        abnormal_reason=abnormal_reason,
        payload_json=payload or {},
    )
    db.add(event)
    return event


def _snapshot(order: Order) -> dict:
    return {
        "status": order.status,
        "paymentStatus": order.payment_status,
        "packageId": order.package_id,
        "packageVersionId": order.package_version_id,
        "amountCents": order.amount_cents,
        "visitAt": order.visit_at.isoformat() if order.visit_at else None,
        "hospitalId": order.hospital_id,
        "department": order.department,
        "guideId": order.guide_id,
    }


def apply_order_change(
    db: Session,
    order: Order,
    changes: dict,
    reason: str,
    operator: User,
    change_type: str = "update",
    user_confirmed: bool = False,
) -> Order:
    """带版本快照的订单变更（手册 §7.6）。"""
    before = _snapshot(order)
    for key, value in changes.items():
        setattr(order, key, value)
    after = _snapshot(order)
    last = db.scalar(
        select(OrderVersion)
        .where(OrderVersion.order_id == order.id)
        .order_by(OrderVersion.version.desc())
    )
    version = OrderVersion(
        id=new_id("over"),
        order_id=order.id,
        version=(last.version + 1) if last else 1,
        before_json=before,
        after_json=after,
        change_type=change_type,
        reason=reason,
        operator_id=operator.id,
        user_confirmed_at=utcnow() if user_confirmed else None,
    )
    db.add(version)
    add_order_event(
        db,
        order,
        f"订单已变更（{change_type}）",
        operator.name,
        event_type=f"order_{change_type}",
        actor_id=operator.id,
    )
    order.updated_at = utcnow()
    return order


def create_order(db: Session, viewer: User, payload) -> Order:
    if viewer.role != "user":
        raise ApiError(403, "仅普通用户可创建预约")
    check_rate(db, viewer.id, "order_create", 10)

    patient = require_patient(db, viewer, payload.patient_id, permissions.ORDER_CREATE)
    patient_id = patient.id
    patient_name = "本人" if patient.self_user_id == viewer.id else patient.display_name

    pricing = quote(db, payload.package_id)
    if not pricing.get("versionId"):
        raise ApiError(409, "套餐价格尚未配置，暂不可下单")

    hospital = get_hospital(db, payload.hospital_id) if payload.hospital_id else None
    selected_branch = (
        get_branch(db, payload.hospital_branch_id)
        if payload.hospital_branch_id
        else None
    )
    hospital_branch_id = ""
    hospital_branch_name = ""
    if payload.hospital_branch_id and not payload.hospital_id:
        raise ApiError(422, "选择院区时必须同时提交医院")
    if payload.hospital_id:
        if not hospital or not hospital.get("verified", True):
            raise ApiError(422, "医院不在核验目录中")
        hospital_name = hospital["name"]
        hospital_id = payload.hospital_id
        if payload.hospital_branch_id:
            if (
                not selected_branch
                or selected_branch.get("hospitalId") != hospital_id
                or selected_branch.get("serviceStatus") != "active"
            ):
                raise ApiError(422, "所选院区不可预约，请重新选择")
            branch_departments = [
                item["name"] for item in list_departments(db, selected_branch["id"])
            ]
            if payload.department not in branch_departments:
                raise ApiError(422, "所选科室不属于当前院区")
            city = selected_branch.get("city") or hospital["city"]
            hospital_branch_id = selected_branch["id"]
            hospital_branch_name = selected_branch["name"]
        else:
            # 兼容旧客户端：未提交院区 ID 时继续使用目录服务返回的默认院区。
            if payload.department not in hospital.get("departments", []):
                raise ApiError(422, "科室不属于该医院可预约范围")
            city = hospital["city"]
            hospital_branch_id = hospital.get("branchId", "")
            fallback_branch = get_branch(db, hospital_branch_id) if hospital_branch_id else None
            hospital_branch_name = fallback_branch.get("name", "") if fallback_branch else ""
    else:
        if not payload.hospital or not payload.hospital.strip():
            raise ApiError(422, "请填写医院名称")
        hospital_name = payload.hospital.strip()
        city = payload.city or "北京市"
        hospital_id = ""

    doctor_name = payload.doctor_name or ""
    if payload.doctor_id:
        doctor = get_doctor(db, payload.doctor_id)
        if doctor:
            if hospital_id and (
                doctor.get("hospitalId") != hospital_id
                or doctor.get("department") != payload.department
            ):
                raise ApiError(422, "所选医生与医院或科室不匹配")
            doctor_name = doctor["name"]

    guide_name = ""
    pick_mode = payload.provider_pick_mode or ("direct" if payload.guide_id else "platform")
    if payload.guide_id:
        guide = get_guide(db, payload.guide_id)
        if not guide or guide.get("reviewStatus") != "approved":
            raise ApiError(422, "陪诊师不可预约")
        if guide.get("city") != city:
            raise ApiError(422, "陪诊师不在该城市服务")
        if (guide.get("serviceStatus") or "available") != "available":
            raise ApiError(422, "该陪诊师当前已暂停接单")
        if payload.hospital_id and payload.hospital_id not in guide.get("hospitalIds", []):
            raise ApiError(422, "该陪诊师不服务所选医院")
        guide_name = guide["name"]
        pick_mode = "direct"
    else:
        pick_mode = "platform"

    visit_at = parse_visit_at(payload.visit_at)
    meet_at = (
        parse_local_datetime(payload.expected_meet_time)
        if payload.expected_meet_time
        else visit_at
    )
    if meet_at > visit_at + timedelta(hours=8):
        raise ApiError(422, "约定见面时间不能晚于就诊时间过多")

    if payload.notes and len(payload.notes) > 500:
        raise ApiError(422, "协助备注过长")

    meeting = payload.meeting
    if meeting:
        detail = (meeting.detail or "").strip()
        if meeting.type == "custom" and not detail:
            raise ApiError(422, "其他地点必须填写说明")
        meeting_data = {
            "type": meeting.type,
            "detail": detail,
            "revision": 1,
            "confirmedBy": ["user"],
            "updatedBy": "user",
        }
    else:
        meeting_data = None

    amount_cents = pricing["priceCents"]
    from app.services import map_directory

    hospital_location = (
        map_directory.branch_location(db, hospital_branch_id)
        if hospital_branch_id
        else map_directory.primary_location(db, hospital_id)
    ) or {}
    order = Order(
        id=new_id("order"),
        owner_id=viewer.id,
        patient_id=patient_id,
        patient_name=patient_name,
        customer_name=viewer.name,
        hospital_id=hospital_id,
        hospital=hospital_name,
        city=city,
        department=payload.department,
        doctor_id=payload.doctor_id or "",
        doctor_name=doctor_name,
        guide_id=payload.guide_id or "",
        guide_name=guide_name,
        meeting=meeting_data,
        visit_at=visit_at,
        expected_meet_time=meet_at,
        departure_address=(payload.departure_address or "").strip()[:255],
        patient_needs=(payload.patient_needs or "").strip()[:120],
        package_id=pricing["packageId"],
        package_version_id=pricing["versionId"],
        amount_cents=amount_cents,
        payment_status=pay.PAYMENT_UNPAID,
        registration_status=payload.registration_status or states.REGISTRATION_NOT_STARTED,
        provider_pick_mode=pick_mode,
        summary_share_consent=bool(payload.summary_share_consent),
        provider_upload_consent=bool(payload.provider_upload_consent),
        medication_pickup_consent=bool(payload.medication_pickup_consent),
        # 历史列：仅供旧页面/报表展示，金额以 amount_cents 为准
        budget_min=amount_cents // 100,
        budget_max=amount_cents // 100,
        service_items=pricing["content"],
        notes=payload.notes or "",
        # 下单时的医院坐标快照（仅已核验 GCJ02；否则留空）
        hospital_latitude=hospital_location.get("latitude"),
        hospital_longitude=hospital_location.get("longitude"),
        hospital_coordinate_system=hospital_location.get("coordinateSystem", ""),
        hospital_branch_id=hospital_branch_id or hospital_location.get("branchId", ""),
        hospital_branch_name=hospital_branch_name or hospital_location.get("branchName", ""),
        status=states.ORDER_WAIT_PROVIDER,
    )
    db.add(order)
    db.flush()
    add_order_event(
        db,
        order,
        "已发送陪诊预约",
        viewer.name,
        event_type="order_created",
        actor_id=viewer.id,
    )
    db.commit()

    if pick_mode == "direct" and payload.guide_id:
        from app.services import matching

        matching.create_invitation(db, order, payload.guide_id)
    return order


def list_orders(db: Session, viewer: User, status: str = "") -> list[Order]:
    if viewer.role == "user":
        stmt = select(Order).where(Order.owner_id == viewer.id)
    elif viewer.role == "guide":
        stmt = select(Order).where(Order.guide_id == viewer.guide_id)
    else:
        raise ApiError(403, "角色不允许")
    if status:
        stmt = stmt.where(Order.status == status)
    return list(db.scalars(stmt.order_by(Order.created_at.desc())).all())


def list_available(db: Session, viewer: User) -> list[tuple[Order, bool]]:
    guide = _guide_for_user(db, viewer)
    if not guide:
        raise ApiError(403, "仅已审核陪诊师可查看订单广场")
    if guide.get("serviceStatus") != "available":
        raise ApiError(403, "陪诊师当前已暂停接单，暂不能查看订单广场")
    orders = db.scalars(
        select(Order)
        .where(
            Order.status == states.ORDER_WAIT_PROVIDER,
            (Order.guide_id == "") | (Order.guide_id == viewer.guide_id),
            Order.city == guide.get("city"),
            Order.hospital_id.in_(guide.get("hospitalIds", [])),
        )
        .order_by(Order.created_at.desc())
    ).all()
    return [(order, bool(order.guide_id)) for order in orders]


def order_access(db: Session, order_id: str, viewer: User) -> tuple[Order, bool]:
    order = db.get(Order, order_id)
    if not order:
        raise ApiError(404, "订单不存在")
    if viewer.id == order.owner_id:
        return order, True
    guide = _guide_for_user(db, viewer)
    if guide and viewer.guide_id == order.guide_id:
        return order, True
    if guide and order.status == states.ORDER_WAIT_PROVIDER and not order.guide_id:
        if _guide_in_scope(guide, order.hospital_id, order.city):
            return order, False
    raise ApiError(403, "无权查看该订单")


def accept_order(db: Session, viewer: User, order_id: str) -> Order:
    guide_model = optional_approved_guide(db, viewer)
    if not guide_model:
        raise ApiError(403, "仅已审核陪诊师可接单")
    # 同一陪诊师串行化：防止并发分配多单（MySQL GET_LOCK；SQLite 单进程直接放行）
    with provider_lock(viewer.guide_id) as acquired:
        if not acquired:
            raise ApiError(409, "系统繁忙，请稍后重试")
        return _accept_order_locked(db, viewer, order_id, guide_model)


def _accept_order_locked(db: Session, viewer: User, order_id: str, guide_model) -> Order:
    guide = serialize_guide(guide_model)
    # 接单资格：审核通过 + 未暂停 + 无进行中订单
    require_accept_eligible(db, guide_model)
    order = db.get(Order, order_id)
    if not order:
        raise ApiError(404, "订单不存在")
    if order.status != states.ORDER_WAIT_PROVIDER:
        raise ApiError(409, "订单已被处理")
    if order.guide_id and order.guide_id != viewer.guide_id:
        raise ApiError(409, "该订单定向给其他陪诊师")
    if not _guide_in_scope(guide, order.hospital_id, order.city):
        raise ApiError(409, "服务范围不匹配")

    settings = get_settings()
    now = utcnow()
    # 重新匹配的订单可能已经付过款：接单后直接进入待履约，不再要求二次支付
    already_paid = order.payment_status == pay.PAYMENT_PAID
    target = states.ORDER_WAIT_SERVICE if already_paid else states.ORDER_WAIT_PAYMENT
    transition(
        db,
        order,
        target,
        allowed_from=(states.ORDER_WAIT_PROVIDER,),
        actor_role="guide",
        values={
            "guide_id": viewer.guide_id,
            "guide_name": guide["name"],
            "accept_at": now,
            "pay_deadline_at": (
                None
                if already_paid
                else now + timedelta(minutes=settings.order_pay_window_minutes)
            ),
            "rematch_at": None,
        },
    )
    db.add(
        ProviderAssignment(
            id=new_id("assign"),
            order_id=order.id,
            provider_id=viewer.guide_id,
            assignment_type=(
                ASSIGNMENT_DIRECT
                if order.provider_pick_mode == "direct"
                else ASSIGNMENT_POOL
            ),
            status="active",
            accepted_at=now,
        )
    )
    add_order_event(
        db,
        order,
        "陪诊师已确认预约",
        viewer.name,
        event_type="order_accepted",
        actor_id=viewer.id,
    )
    db.commit()
    return order


def cancel_order(db: Session, viewer: User, order_id: str, reason: str) -> Order:
    """取消/退款按阶段判定，见 `services/aftersale.py`（手册 §10.1–10.2）。"""
    from app.services import admin as admin_service
    from app.services import aftersale, late, matching

    order = db.get(Order, order_id)
    if order is None:
        raise ApiError(404, "订单不存在")
    result = aftersale.cancel(db, viewer, order_id, reason)
    if result.status in (states.ORDER_CANCELLED, states.ORDER_AFTERSALE):
        late.release_assignment_on_cancel(db, result, reason or "订单取消")
        matching.cancel_pending_invitations(db, result.id, reason)
        admin_service.cancel_pending_replacements(db, result.id)
        db.commit()
    return result


NODE_EVENT_TYPES = {
    "到达医院": "arrived_hospital",
    "开始陪诊": "service_started",
    "添加服务节点": "service_note",
    "完成交接": "completion_submitted",
}


def add_order_event_record(
    db: Session, viewer: User, order_id: str, title: str, payload: dict | None = None
) -> Order:
    order = db.get(Order, order_id)
    guide = _guide_for_user(db, viewer)
    if not order or not guide or viewer.guide_id != order.guide_id:
        raise ApiError(403, "仅接单陪诊师可记录服务节点")
    node_type = NODE_EVENT_TYPES.get(title)
    if node_type is None:
        raise ApiError(422, "不支持的服务节点")
    recorded = set(
        db.scalars(
            select(OrderEvent.event_type).where(OrderEvent.order_id == order_id)
        ).all()
    )

    if title == "到达医院":
        if order.status != states.ORDER_WAIT_SERVICE or node_type in recorded:
            raise ApiError(409, "当前状态不可记录到院")
        new_status = states.ORDER_IN_SERVICE
        started = utcnow()
    elif title == "开始陪诊":
        if order.status != states.ORDER_IN_SERVICE or node_type in recorded:
            raise ApiError(409, "请先到院，且开始陪诊只能记录一次")
        new_status = states.ORDER_IN_SERVICE
        started = order.service_started_at
    elif title == "添加服务节点":
        if order.status != states.ORDER_IN_SERVICE:
            raise ApiError(409, "请在开始陪诊后添加节点")
        new_status = states.ORDER_IN_SERVICE
        started = order.service_started_at
    else:
        if order.status != states.ORDER_IN_SERVICE:
            raise ApiError(409, "请先开始陪诊")
        new_status = states.ORDER_PENDING_CONFIRM
        started = order.service_started_at

    if new_status != order.status:
        values = {}
        if title == "到达医院":
            values["service_started_at"] = started
        transition(db, order, new_status, values=values or None)
    add_order_event(
        db,
        order,
        EVENT_TITLES.get(title, title),
        viewer.name,
        event_type=node_type,
        actor_id=viewer.id,
        source="manual" if (payload or {}).get("manual") else "gps",
        payload=payload or {},
        latitude=(payload or {}).get("latitude"),
        longitude=(payload or {}).get("longitude"),
        accuracy=(payload or {}).get("accuracy"),
        abnormal_reason=(payload or {}).get("abnormalReason") or "",
    )
    db.commit()
    return order


def confirm_completion(db: Session, viewer: User, order_id: str) -> Order:
    from app.services import settlement

    order = db.get(Order, order_id)
    if not order:
        raise ApiError(404, "订单不存在")
    if order.owner_id != viewer.id:
        raise ApiError(403, "仅下单人可确认完成")
    if order.status != states.ORDER_PENDING_CONFIRM:
        raise ApiError(409, "当前订单状态无需确认")
    now = utcnow()
    transition(
        db,
        order,
        states.ORDER_COMPLETED,
        allowed_from=(states.ORDER_PENDING_CONFIRM,),
        actor_role="user",
        values={"completed_at": now},
    )
    settlement.settle_on_completion(db, order)
    add_order_event(
        db,
        order,
        "用户已确认完成",
        viewer.name,
        event_type="completed",
        actor_id=viewer.id,
    )
    db.commit()
    return order


def auto_confirm_completions(db: Session, now=None) -> int:
    """陪诊师提交完成记录 24 小时内无异议 → 自动完成（手册 §10.3）。"""
    from app.services import settlement

    settings = get_settings()
    moment = now or utcnow()
    deadline = moment - timedelta(hours=settings.completion_confirm_hours)
    rows = db.scalars(
        select(Order).where(Order.status == states.ORDER_PENDING_CONFIRM)
    ).all()
    completed = 0
    for order in rows:
        submitted = db.scalar(
            select(OrderEvent.at)
            .where(
                OrderEvent.order_id == order.id,
                OrderEvent.event_type == "completion_submitted",
            )
            .order_by(OrderEvent.at.desc())
        )
        if submitted is None or submitted > deadline:
            continue
        # 条件更新：用户同时点"确认完成"时，只有一个事务能完成订单
        if not try_transition(
            db,
            order,
            states.ORDER_COMPLETED,
            allowed_from=(states.ORDER_PENDING_CONFIRM,),
            values={"completed_at": moment},
        ):
            continue
        settlement.settle_on_completion(db, order)
        add_order_event(
            db,
            order,
            "24 小时无异议，系统自动完成订单",
            "系统",
            event_type="auto_completed",
            source="system",
        )
        completed += 1
    if completed:
        db.commit()
    return completed


def add_review(db: Session, viewer: User, order_id: str, rating: int, content: str) -> Order:
    order = db.get(Order, order_id)
    if not order:
        raise ApiError(404, "订单不存在")
    if order.owner_id != viewer.id:
        raise ApiError(403, "仅创建者可评价")
    if order.status != states.ORDER_COMPLETED:
        raise ApiError(409, "订单未完成")
    if db.scalar(select(Review).where(Review.order_id == order_id)):
        raise ApiError(409, "订单已评价")

    review = Review(id=new_id("review"), order_id=order_id, rating=rating, content=content)
    db.add(review)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(409, "订单已评价") from exc
    return order


def reschedule(db: Session, viewer: User, order_id: str, payload: dict) -> Order:
    order = db.get(Order, order_id)
    if not order:
        raise ApiError(404, "订单不存在")
    if order.owner_id != viewer.id:
        raise ApiError(403, "仅创建者可修改订单")
    if order.status not in (states.ORDER_WAIT_PROVIDER, states.ORDER_WAIT_PAYMENT):
        raise ApiError(409, "当前订单状态不可改期")
    visit_at = parse_visit_at(payload.get("visitAt", ""))
    changes = {"visit_at": visit_at}
    meet = payload.get("expectedMeetTime")
    if meet:
        meet_at = parse_local_datetime(meet)
        if meet_at > visit_at + timedelta(hours=8):
            raise ApiError(422, "约定见面时间不能晚于就诊时间过多")
        changes["expected_meet_time"] = meet_at
    reason = str(payload.get("reason") or "用户改期")[:200]
    apply_order_change(db, order, changes, reason, viewer, "reschedule", user_confirmed=True)
    db.commit()
    return order


def change_hospital(db: Session, viewer: User, order_id: str, payload: dict) -> Order:
    order = db.get(Order, order_id)
    if not order:
        raise ApiError(404, "订单不存在")
    if order.owner_id != viewer.id:
        raise ApiError(403, "仅创建者可修改订单")
    if order.status not in (states.ORDER_WAIT_PROVIDER, states.ORDER_WAIT_PAYMENT):
        raise ApiError(409, "当前订单状态不可换院")
    hospital_id = payload.get("hospitalId") or ""
    hospital = get_hospital(db, hospital_id)
    if not hospital or not hospital.get("verified", True):
        raise ApiError(422, "医院不在核验目录中")
    department = payload.get("department") or order.department
    if department not in hospital.get("departments", []):
        raise ApiError(422, "科室不属于该医院可预约范围")
    changes = {
        "hospital_id": hospital_id,
        "hospital": hospital["name"],
        "city": hospital["city"],
        "department": department,
        "registration_status": states.REGISTRATION_CHANGED,
    }
    reason = str(payload.get("reason") or "用户换院")[:200]
    apply_order_change(db, order, changes, reason, viewer, "change_hospital", user_confirmed=True)
    db.commit()
    return order
