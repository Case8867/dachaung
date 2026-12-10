"""售后：投诉、取消阶段与退款（手册 §10.1–10.5）。

退款规则：
- 未支付：直接关闭，不产生退款；
- 已支付但陪诊师未出发：原则上全额退款（已确认规则，直接执行）；
- 已出发/已到达/服务已开始：需要【待配置】的固定补偿或阶段比例。
  未配置时**不自行编造比例**，订单进入售后由客服核定退款。
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import permissions, states
from app.core.responses import ApiError
from app.core.security import new_id, utcnow
from app.models import Order, OrderComplaint, OrderEvent, User
from app.models import payment as pay
from app.models.fulfillment import COMPLAINT_PENDING
from app.services import payments, settlement
from app.services.order_state import transition

STAGE_NOT_STARTED = "PROVIDER_NOT_DEPARTED"
STAGE_DEPARTED = "PROVIDER_DEPARTED"
STAGE_ARRIVED = "PROVIDER_ARRIVED"
STAGE_SERVING = "SERVICE_STARTED"

COMPLAINT_TYPES = ("service_quality", "late", "medication", "fee", "other")


def _stage(db: Session, order: Order) -> str:
    if order.service_started_at is not None:
        return STAGE_SERVING
    arrived = db.scalar(
        select(OrderEvent.id).where(
            OrderEvent.order_id == order.id,
            OrderEvent.event_type == "arrived_hospital",
        )
    )
    if arrived:
        return STAGE_ARRIVED
    departed = db.scalar(
        select(OrderEvent.id).where(
            OrderEvent.order_id == order.id,
            OrderEvent.event_type == "provider_departed",
        )
    )
    if departed:
        return STAGE_DEPARTED
    return STAGE_NOT_STARTED


def cancel(db: Session, viewer: User, order_id: str, reason: str) -> Order:
    order = db.get(Order, order_id)
    if order is None:
        raise ApiError(404, "订单不存在")
    if order.owner_id != viewer.id:
        raise ApiError(403, "仅创建者可取消订单")
    if order.status not in (
        states.ORDER_WAIT_PROVIDER,
        states.ORDER_WAIT_PAYMENT,
        states.ORDER_WAIT_SERVICE,
        states.ORDER_IN_SERVICE,
    ):
        raise ApiError(409, "当前订单状态不允许取消")

    stage = _stage(db, order)
    prev_status = order.status
    paid = order.payment_status == pay.PAYMENT_PAID
    cancellable = (
        states.ORDER_WAIT_PROVIDER,
        states.ORDER_WAIT_PAYMENT,
        states.ORDER_WAIT_SERVICE,
        states.ORDER_IN_SERVICE,
    )

    if not paid:
        transition(
            db,
            order,
            states.ORDER_CANCELLED,
            allowed_from=cancellable,
            actor_role="user",
            values={"settlement_status": "CANCELLED_UNPAID", "cancel_stage": stage},
        )
        add_event(db, order, "订单已取消：" + (reason or "用户取消"), "order_cancelled", viewer)
        db.commit()
        return order

    # 原陪诊师违约（已进入重新匹配或迟到超 30 分钟）导致患者取消：原则上全额退款，
    # 不受"已出发/已到达"阶段限制。
    if order.rematch_at is not None or order.late_stage >= 3:
        refund = payments.refund_order(db, order, order.amount_cents, reason or "陪诊师违约取消")
        transition(
            db,
            order,
            states.ORDER_CANCELLED,
            allowed_from=cancellable,
            actor_role="user",
            values={
                "refund_cents": refund.amount_cents if refund else order.amount_cents,
                "settlement_status": "REFUNDED",
                "cancel_stage": "PROVIDER_DEFAULT",
            },
        )
        add_event(
            db,
            order,
            "因陪诊师违约取消订单，已全额退款",
            "order_cancelled_provider_default",
            viewer,
            payload={"stage": stage, "reason": reason or ""},
        )
        db.commit()
        return order

    if stage == STAGE_NOT_STARTED:
        refund = payments.refund_order(db, order, order.amount_cents, reason or "用户取消")
        transition(
            db,
            order,
            states.ORDER_CANCELLED,
            allowed_from=cancellable,
            actor_role="user",
            values={
                "refund_cents": refund.amount_cents if refund else order.amount_cents,
                "settlement_status": "REFUNDED",
                "cancel_stage": stage,
            },
        )
        add_event(
            db,
            order,
            "陪诊师未出发，已按规则全额退款",
            "order_cancelled",
            viewer,
        )
        db.commit()
        return order

    # 已出发/已到达/服务中：补偿金额待配置，转售后由客服核定
    transition(
        db,
        order,
        states.ORDER_AFTERSALE,
        allowed_from=cancellable,
        actor_role="user",
        values={
            "settlement_status": "REFUND_PENDING_MANUAL",
            "cancel_stage": stage,
            "pre_aftersale_status": prev_status,
        },
    )
    add_event(
        db,
        order,
        "已提交取消申请，等待客服核定退款",
        "order_cancel_requested",
        viewer,
        payload={"stage": stage, "reason": reason or ""},
    )
    db.commit()
    return order


def add_event(
    db: Session,
    order: Order,
    title: str,
    event_type: str,
    actor: User | None,
    payload: dict | None = None,
) -> OrderEvent:
    event = OrderEvent(
        id=new_id("event"),
        order_id=order.id,
        title=title,
        at=utcnow(),
        by_name=actor.name if actor else "系统",
        event_type=event_type,
        actor_id=actor.id if actor else "",
        source="user" if actor else "system",
        payload_json=payload or {},
    )
    db.add(event)
    return event


def create_complaint(db: Session, viewer: User, order_id: str, payload: dict) -> dict:
    order = db.get(Order, order_id)
    if order is None:
        raise ApiError(404, "订单不存在")
    is_owner = order.owner_id == viewer.id
    if not is_owner and not permissions.has_permission(
        db, viewer, order.patient_id, permissions.ORDER_PAY
    ):
        raise ApiError(403, "仅下单人或代付家属可投诉")
    complaint_type = str(payload.get("complaintType") or "other")
    if complaint_type not in COMPLAINT_TYPES:
        raise ApiError(422, "投诉类型无效")
    description = str(payload.get("description") or "").strip()
    if len(description) < 5:
        raise ApiError(422, "请补充投诉说明")
    if order.status in (states.ORDER_WAIT_PROVIDER, states.ORDER_WAIT_PAYMENT):
        raise ApiError(409, "订单尚未开始服务，可直接取消")

    complaint = OrderComplaint(
        id=new_id("complaint"),
        order_id=order.id,
        applicant_id=viewer.id,
        complaint_type=complaint_type,
        description=description[:1000],
        evidence_refs=payload.get("evidenceRefs") or [],
        status=COMPLAINT_PENDING,
    )
    db.add(complaint)
    prev_status = order.status
    # 争议订单暂停结算；处理完成后按结果恢复或终止（见 admin.resolve_complaint）
    transition(
        db,
        order,
        states.ORDER_AFTERSALE,
        actor_role="user",
        values={
            "pre_aftersale_status": prev_status,
            "settlement_status": "PAUSED_DISPUTE",
        },
    )
    settlement.pause_for_dispute(db, order)
    add_event(
        db,
        order,
        "用户发起投诉，订单进入售后处理",
        "complaint_created",
        viewer,
        payload={"complaintId": complaint.id, "type": complaint_type},
    )
    db.commit()
    return serialize_complaint(complaint, as_family=not is_owner)


def serialize_complaint(row: OrderComplaint, as_family: bool = False) -> dict:
    return {
        "id": row.id,
        "orderId": row.order_id,
        "complaintType": row.complaint_type,
        "description": row.description,
        "status": row.status,
        "result": row.result,
        "createdAt": row.created_at.isoformat() + "Z",
        "handledAt": row.handled_at.isoformat() + "Z" if row.handled_at else None,
        "applicantRole": "family" if as_family else "owner",
    }


def list_complaints(db: Session, order: Order) -> list[dict]:
    rows = db.scalars(
        select(OrderComplaint)
        .where(OrderComplaint.order_id == order.id)
        .order_by(OrderComplaint.created_at.desc())
    ).all()
    return [serialize_complaint(row) for row in rows]
