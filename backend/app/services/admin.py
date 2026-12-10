"""后台运营（手册 §16）：工作台、订单查询与详情、售后队列、人工更换陪诊师、
投诉处理、人工退款、结算状态与审计查询。

原则：
- 客服/财务只看订单与售后必要字段，默认不返回健康资料正文；
- 每个写操作都写 `audit_logs`（谁、做什么、结果、依据）；
- 人工退款不得超过已收金额，且只走原渠道。
"""

from datetime import datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core import states
from app.core.audit import write_audit
from app.core.responses import ApiError
from app.core.security import new_id, utcnow
from app.core.serialize import serialize_order
from app.core.timeutil import parse_local_date
from app.models import (
    AuditLog,
    Guide,
    Order,
    OrderComplaint,
    OrderEvent,
    OrderVersion,
    ProviderAssignment,
    ProviderReplacementRequest,
    ProviderSettlement,
    Refund,
    SettlementRecovery,
    User,
)
from app.models import payment as pay
from app.models.admin_ops import (
    REPLACEMENT_CANCELLED,
    REPLACEMENT_CONFIRMED,
    REPLACEMENT_PENDING,
    REPLACEMENT_REJECTED,
)
from app.models.fulfillment import (
    COMPLAINT_PENDING,
    COMPLAINT_REJECTED,
    COMPLAINT_RESOLVED,
)
from app.services import payments, settlement
from app.services.order_state import transition

SETTLEMENT_STATUSES = ("INITIATED", "SETTLED", "CANCELLED")

ORDER_SUMMARY_FIELDS = (
    "id",
    "patientName",
    "hospital",
    "department",
    "visitAt",
    "createdAt",
    "status",
    "paymentStatus",
    "amountCents",
    "upgradeAmountCents",
    "settlementStatus",
    "guideName",
    "lateStage",
    "cancelStage",
    "refundCents",
)


def _summary(order: Order, viewer: User, db: Session) -> dict:
    data = serialize_order(order, viewer, db)
    return {key: data[key] for key in ORDER_SUMMARY_FIELDS}


def list_orders(
    db: Session,
    viewer: User,
    status: str = "",
    limit: int = 50,
    offset: int = 0,
    keyword: str = "",
    city: str = "",
    date_from: str = "",
    date_to: str = "",
) -> dict:
    size = max(1, min(int(limit or 50), 200))
    skip = max(0, int(offset or 0))
    stmt = select(Order).order_by(Order.created_at.desc())
    if status:
        stmt = stmt.where(Order.status == status)
    if city:
        stmt = stmt.where(Order.city == city)
    if keyword:
        like = f"%{keyword.strip()}%"
        stmt = stmt.where(
            or_(
                Order.id.like(like),
                Order.patient_name.like(like),
                Order.hospital.like(like),
            )
        )
    if date_from:
        stmt = stmt.where(Order.created_at >= _parse_day(date_from))
    if date_to:
        stmt = stmt.where(Order.created_at < _parse_day(date_to) + timedelta(days=1))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.limit(size).offset(skip)).all()
    return {
        "items": [_summary(order, viewer, db) for order in rows],
        "total": total,
        "limit": size,
        "offset": skip,
    }


def _parse_day(value: str) -> datetime:
    parsed = parse_local_date(value)
    return datetime(parsed.year, parsed.month, parsed.day)


def get_order_detail(db: Session, viewer: User, order_id: str) -> dict:
    order = db.get(Order, order_id)
    if order is None:
        raise ApiError(404, "订单不存在")
    events = db.scalars(
        select(OrderEvent).where(OrderEvent.order_id == order.id).order_by(OrderEvent.at)
    ).all()
    assignments = db.scalars(
        select(ProviderAssignment)
        .where(ProviderAssignment.order_id == order.id)
        .order_by(ProviderAssignment.accepted_at)
    ).all()
    payment_rows = db.scalars(
        select(pay.PaymentOrder)
        .where(pay.PaymentOrder.order_id == order.id)
        .order_by(pay.PaymentOrder.created_at)
    ).all()
    refunds = db.scalars(
        select(Refund).where(Refund.order_id == order.id).order_by(Refund.created_at)
    ).all()
    versions = db.scalars(
        select(OrderVersion)
        .where(OrderVersion.order_id == order.id)
        .order_by(OrderVersion.version)
    ).all()
    complaints = db.scalars(
        select(OrderComplaint).where(OrderComplaint.order_id == order.id)
    ).all()
    replacements = db.scalars(
        select(ProviderReplacementRequest)
        .where(ProviderReplacementRequest.order_id == order.id)
        .order_by(ProviderReplacementRequest.created_at.desc())
    ).all()
    return {
        **_summary(order, viewer, db),
        "ownerId": order.owner_id,
        "city": order.city,
        "packageId": order.package_id,
        "packageVersionId": order.package_version_id,
        "registrationStatus": order.registration_status,
        "providerPickMode": order.provider_pick_mode,
        "expectedMeetTime": order.expected_meet_time.isoformat() + "Z"
        if order.expected_meet_time
        else None,
        "acceptAt": order.accept_at.isoformat() + "Z" if order.accept_at else None,
        "paidAt": order.paid_at.isoformat() + "Z" if order.paid_at else None,
        "completedAt": order.completed_at.isoformat() + "Z" if order.completed_at else None,
        "events": [
            {
                "id": row.id,
                "title": row.title,
                "type": row.event_type,
                "source": row.source,
                "at": row.at.isoformat() + "Z",
                "by": row.by_name,
                "abnormalReason": row.abnormal_reason,
            }
            for row in events
        ],
        "assignments": [
            {
                "id": row.id,
                "providerId": row.provider_id,
                "type": row.assignment_type,
                "status": row.status,
                "acceptedAt": row.accepted_at.isoformat() + "Z",
                "releasedAt": row.released_at.isoformat() + "Z" if row.released_at else None,
                "changeReason": row.change_reason,
            }
            for row in assignments
        ],
        "payments": [
            {
                "id": row.id,
                "type": row.payment_type,
                "amountCents": row.amount_cents,
                "status": row.status,
                "paidAt": row.paid_at.isoformat() + "Z" if row.paid_at else None,
            }
            for row in payment_rows
        ],
        "refunds": [
            {
                "id": row.id,
                "paymentId": row.payment_id,
                "amountCents": row.amount_cents,
                "reason": row.reason,
                "status": row.status,
                "failureReason": row.failure_reason,
                "createdAt": row.created_at.isoformat() + "Z",
            }
            for row in refunds
        ],
        "versions": [
            {
                "id": row.id,
                "version": row.version,
                "changeType": row.change_type,
                "reason": row.reason,
                "createdAt": row.created_at.isoformat() + "Z",
            }
            for row in versions
        ],
        "complaints": [
            {
                "id": row.id,
                "type": row.complaint_type,
                "status": row.status,
                "description": row.description,
                "createdAt": row.created_at.isoformat() + "Z",
            }
            for row in complaints
        ],
        "replacementRequests": [
            {
                "id": row.id,
                "fromProviderId": row.from_provider_id,
                "toProviderId": row.to_provider_id,
                "status": row.status,
                "reason": row.reason,
                "createdAt": row.created_at.isoformat() + "Z",
            }
            for row in replacements
        ],
    }


def dashboard(db: Session) -> dict:
    local_now = utcnow() + timedelta(hours=8)
    local_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    today_start = local_start - timedelta(hours=8)

    def count(status: str) -> int:
        return db.scalar(select(func.count(Order.id)).where(Order.status == status)) or 0

    return {
        "todayOrders": db.scalar(
            select(func.count(Order.id)).where(Order.created_at >= today_start)
        )
        or 0,
        "waitProvider": count(states.ORDER_WAIT_PROVIDER),
        "waitPayment": count(states.ORDER_WAIT_PAYMENT),
        "waitService": count(states.ORDER_WAIT_SERVICE),
        "inService": count(states.ORDER_IN_SERVICE),
        "pendingConfirm": count(states.ORDER_PENDING_CONFIRM),
        "afterSale": count(states.ORDER_AFTERSALE),
        "pendingComplaints": db.scalar(
            select(func.count(OrderComplaint.id)).where(OrderComplaint.status == "PENDING")
        )
        or 0,
        "pendingProviders": db.scalar(
            select(func.count(Guide.id)).where(Guide.review_status == "pending")
        )
        or 0,
        "pendingRefunds": db.scalar(
            select(func.count(Refund.id)).where(Refund.status == pay.PAYMENT_REFUND_PENDING)
        )
        or 0,
    }


def list_late_orders(db: Session, viewer: User, limit: int = 50) -> list[dict]:
    rows = db.scalars(
        select(Order)
        .where(Order.late_stage > 0)
        .order_by(Order.late_stage.desc(), Order.updated_at.desc())
        .limit(max(1, min(limit, 200)))
    ).all()
    return [_summary(order, viewer, db) for order in rows]


def list_rematches(db: Session, viewer: User, limit: int = 50) -> list[dict]:
    rows = db.scalars(
        select(Order)
        .where(
            or_(
                Order.rematch_at.is_not(None),
                Order.cs_handoff_at.is_not(None),
            )
        )
        .order_by(Order.updated_at.desc())
        .limit(max(1, min(limit, 200)))
    ).all()
    return [_summary(order, viewer, db) for order in rows]


def propose_replacement(db: Session, viewer: User, order_id: str, payload: dict) -> dict:
    order = db.get(Order, order_id)
    if order is None:
        raise ApiError(404, "订单不存在")
    if order.status not in (
        states.ORDER_WAIT_SERVICE,
        states.ORDER_IN_SERVICE,
        states.ORDER_AFTERSALE,
    ):
        raise ApiError(409, "当前订单状态不可更换陪诊师")
    to_provider_id = str(payload.get("toProviderId") or "").strip()
    reason = str(payload.get("reason") or "").strip()
    if not to_provider_id:
        raise ApiError(422, "请选择新的陪诊师")
    if len(reason) < 5:
        raise ApiError(422, "请填写更换原因（至少 5 个字）")
    if to_provider_id == order.guide_id:
        raise ApiError(422, "新陪诊师与当前陪诊师相同")

    target = db.get(Guide, to_provider_id)
    if target is None or target.review_status != "approved":
        raise ApiError(422, "新陪诊师未通过审核")
    if order.hospital_id and order.hospital_id not in (target.hospital_ids or []):
        raise ApiError(422, "新陪诊师不在该医院服务范围")

    pending = db.scalar(
        select(ProviderReplacementRequest).where(
            ProviderReplacementRequest.order_id == order.id,
            ProviderReplacementRequest.status == REPLACEMENT_PENDING,
        )
    )
    if pending is not None:
        raise ApiError(409, "该订单已有待用户确认的更换申请")

    request = ProviderReplacementRequest(
        id=new_id("replace"),
        order_id=order.id,
        from_provider_id=order.guide_id,
        to_provider_id=to_provider_id,
        reason=reason[:200],
        status=REPLACEMENT_PENDING,
        proposed_by=viewer.id,
    )
    db.add(request)
    db.add(
        OrderEvent(
            id=new_id("event"),
            order_id=order.id,
            title="客服推荐更换陪诊师，等待用户确认",
            by_name=viewer.name,
            event_type="replacement_proposed",
            actor_id=viewer.id,
            source="system",
            payload_json={"toProviderId": to_provider_id, "reason": reason[:200]},
        )
    )
    write_audit(
        db,
        viewer,
        "order.replacement.propose",
        "order",
        order.id,
        purpose=reason,
        detail={"toProviderId": to_provider_id},
    )
    db.commit()
    return serialize_replacement(db, request)


def serialize_replacement(db: Session, row: ProviderReplacementRequest) -> dict:
    target = db.get(Guide, row.to_provider_id)
    previous = db.get(Guide, row.from_provider_id) if row.from_provider_id else None
    return {
        "id": row.id,
        "orderId": row.order_id,
        "fromProviderId": row.from_provider_id,
        "fromProviderName": previous.name if previous else "",
        "toProviderId": row.to_provider_id,
        "toProviderName": target.name if target else "",
        "reason": row.reason,
        "status": row.status,
        "createdAt": row.created_at.isoformat() + "Z",
        "confirmedAt": row.confirmed_at.isoformat() + "Z" if row.confirmed_at else None,
    }


def list_replacements(db: Session, order_id: str) -> list[dict]:
    rows = db.scalars(
        select(ProviderReplacementRequest)
        .where(ProviderReplacementRequest.order_id == order_id)
        .order_by(ProviderReplacementRequest.created_at.desc())
    ).all()
    return [serialize_replacement(db, row) for row in rows]


def confirm_replacement(
    db: Session, viewer: User, order_id: str, request_id: str, accept: bool
) -> dict:
    order = db.get(Order, order_id)
    if order is None:
        raise ApiError(404, "订单不存在")
    if order.owner_id != viewer.id:
        raise ApiError(403, "仅下单人可确认更换陪诊师")
    request = db.get(ProviderReplacementRequest, request_id)
    if request is None or request.order_id != order.id:
        raise ApiError(404, "更换申请不存在")
    if request.status != REPLACEMENT_PENDING:
        raise ApiError(409, "该申请已处理")

    if not accept:
        request.status = REPLACEMENT_REJECTED
        request.confirmed_by = viewer.id
        request.confirmed_at = utcnow()
        db.add(
            OrderEvent(
                id=new_id("event"),
                order_id=order.id,
                title="用户拒绝更换陪诊师",
                by_name=viewer.name,
                event_type="replacement_rejected",
                actor_id=viewer.id,
                source="user",
            )
        )
        db.commit()
        return serialize_replacement(db, request)

    target = db.get(Guide, request.to_provider_id)
    if target is None or target.review_status != "approved":
        raise ApiError(409, "新陪诊师资格已失效，请联系客服")

    current = db.scalar(
        select(ProviderAssignment).where(
            ProviderAssignment.order_id == order.id,
            ProviderAssignment.status == "active",
        )
    )
    if current is not None:
        current.status = "released"
        current.released_at = utcnow()
        current.change_reason = "客服协调更换陪诊师（用户已确认）"
    db.add(
        ProviderAssignment(
            id=new_id("assign"),
            order_id=order.id,
            provider_id=target.id,
            assignment_type="replacement",
            status="active",
            accepted_at=utcnow(),
            change_reason=request.reason,
        )
    )
    order.guide_id = target.id
    order.guide_name = target.name
    order.late_stage = 0
    request.status = REPLACEMENT_CONFIRMED
    request.confirmed_by = viewer.id
    request.confirmed_at = utcnow()
    db.add(
        OrderEvent(
            id=new_id("event"),
            order_id=order.id,
            title="用户确认更换陪诊师，订单编号保持不变",
            by_name=viewer.name,
            event_type="provider_replaced",
            actor_id=viewer.id,
            source="user",
            payload_json={"fromProviderId": request.from_provider_id, "toProviderId": target.id},
        )
    )
    write_audit(
        db,
        viewer,
        "order.replacement.confirm",
        "order",
        order.id,
        purpose="用户确认更换陪诊师",
        detail={"requestId": request.id, "toProviderId": target.id},
    )
    db.commit()
    return serialize_replacement(db, request)


def cancel_pending_replacements(db: Session, order_id: str) -> int:
    """订单取消时终止待患者确认的更换陪诊师流程。"""
    rows = db.scalars(
        select(ProviderReplacementRequest).where(
            ProviderReplacementRequest.order_id == order_id,
            ProviderReplacementRequest.status == REPLACEMENT_PENDING,
        )
    ).all()
    for row in rows:
        row.status = REPLACEMENT_CANCELLED
    return len(rows)


def _apply_aftersale_outcome(db: Session, order: Order, outcome: str) -> None:
    """按售后来源与真实支付/退款事实执行结案；不猜测原状态。"""
    if order.status != states.ORDER_AFTERSALE:
        raise ApiError(409, "订单当前不在售后状态")
    if outcome in ("resume", "complete") and order.payment_status == pay.PAYMENT_REFUNDED:
        raise ApiError(409, "订单已全额退款，不能恢复履约")
    if outcome == "cancel":
        if order.payment_status not in (pay.PAYMENT_UNPAID, pay.PAYMENT_REFUNDED):
            raise ApiError(409, "请先完成退款再以取消结案")
        transition(
            db,
            order,
            states.ORDER_CANCELLED,
            allowed_from=(states.ORDER_AFTERSALE,),
            actor_role="staff",
            values={"settlement_status": "REFUNDED"},
        )
        settlement.cancel_for_order(db, order)
        return
    if outcome == "complete":
        existing = db.scalar(
            select(ProviderSettlement).where(ProviderSettlement.order_id == order.id)
        )
        transition(
            db,
            order,
            states.ORDER_COMPLETED,
            allowed_from=(states.ORDER_AFTERSALE,),
            actor_role="staff",
            values={"settlement_status": "SETTLEMENT_INITIATED" if existing else ""},
        )
        settlement.resume_after_dispute(db, order)
        return

    pre = order.pre_aftersale_status
    if not pre or pre in (states.ORDER_AFTERSALE, states.ORDER_CANCELLED):
        raise ApiError(409, "缺少合法的原订单状态，不能恢复")
    if pre not in (
        states.ORDER_WAIT_PROVIDER,
        states.ORDER_WAIT_SERVICE,
        states.ORDER_IN_SERVICE,
        states.ORDER_PENDING_CONFIRM,
        states.ORDER_COMPLETED,
    ):
        raise ApiError(409, "原订单状态不合法，不能恢复")
    values: dict = {"settlement_status": ""}
    if pre == states.ORDER_WAIT_PROVIDER:
        # 客服协调恢复：清掉旧的超时/重匹配标记，回到抢单池重新匹配
        values.update({"rematch_at": None, "cs_handoff_at": None, "aftersale_source": ""})
    transition(
        db,
        order,
        pre,
        allowed_from=(states.ORDER_AFTERSALE,),
        actor_role="staff",
        values=values,
    )
    settlement.resume_after_dispute(db, order)


def resolve_complaint(
    db: Session, viewer: User, complaint_id: str, payload: dict
) -> dict:
    complaint = db.get(OrderComplaint, complaint_id)
    if complaint is None:
        raise ApiError(404, "投诉不存在")
    status = str(payload.get("status") or COMPLAINT_RESOLVED).upper()
    if status not in (COMPLAINT_RESOLVED, COMPLAINT_REJECTED):
        raise ApiError(422, "处理结果只能是 resolved 或 rejected")
    result = str(payload.get("result") or "").strip()
    if len(result) < 5:
        raise ApiError(422, "请填写处理结论")
    outcome = str(payload.get("orderOutcome") or "resume").lower()
    if outcome not in ("cancel", "complete", "resume"):
        raise ApiError(422, "orderOutcome 只能是 cancel/complete/resume")

    # 幂等：只有待处理投诉可处理，并发/重复提交只有一次成功
    from sqlalchemy import update as _update

    claimed = db.execute(
        _update(OrderComplaint)
        .where(
            OrderComplaint.id == complaint.id,
            OrderComplaint.status == COMPLAINT_PENDING,
        )
        .values(
            status=status,
            result=result[:500],
            handler_id=viewer.id,
            handled_at=utcnow(),
        )
    )
    if claimed.rowcount != 1:
        raise ApiError(409, "投诉已处理，请勿重复提交")
    db.refresh(complaint)

    order = db.get(Order, complaint.order_id)
    if order is not None:
        _apply_aftersale_outcome(db, order, outcome)

    write_audit(
        db,
        viewer,
        "complaint.resolve",
        "complaint",
        complaint.id,
        purpose=result,
        detail={"status": status, "outcome": outcome, "orderId": complaint.order_id},
    )
    db.commit()
    return {
        "id": complaint.id,
        "status": complaint.status,
        "result": complaint.result,
        "handledAt": complaint.handled_at.isoformat() + "Z",
    }


def resolve_aftersale(
    db: Session, viewer: User, order_id: str, payload: dict
) -> dict:
    """处理没有投诉记录、但订单处于售后的情况（如重新匹配超时转客服）。"""
    order = db.get(Order, order_id)
    if order is None:
        raise ApiError(404, "订单不存在")
    if order.status != states.ORDER_AFTERSALE:
        raise ApiError(409, "订单当前不在售后状态")
    pending_complaint = db.scalar(
        select(OrderComplaint.id).where(
            OrderComplaint.order_id == order.id,
            OrderComplaint.status == COMPLAINT_PENDING,
        )
    )
    if pending_complaint:
        raise ApiError(409, "该订单存在待处理投诉，请通过投诉处理入口处理")
    outcome = str(payload.get("orderOutcome") or "resume").lower()
    if outcome not in ("cancel", "complete", "resume"):
        raise ApiError(422, "orderOutcome 只能是 cancel/complete/resume")
    note = str(payload.get("result") or "").strip()
    if len(note) < 5:
        raise ApiError(422, "请填写处理结论")

    _apply_aftersale_outcome(db, order, outcome)
    write_audit(
        db,
        viewer,
        "aftersale.resolve",
        "order",
        order.id,
        purpose=note,
        detail={"outcome": outcome, "source": order.aftersale_source},
    )
    db.commit()
    return {
        "orderId": order.id,
        "status": order.status,
        "settlementStatus": order.settlement_status,
        "source": order.aftersale_source,
    }


def list_aftersale_orders(db: Session, limit: int = 50) -> list[dict]:
    rows = db.scalars(
        select(Order)
        .where(Order.status == states.ORDER_AFTERSALE)
        .order_by(Order.updated_at.desc())
        .limit(max(1, min(limit, 200)))
    ).all()
    result = []
    for order in rows:
        pending = db.scalar(
            select(OrderComplaint.id).where(
                OrderComplaint.order_id == order.id,
                OrderComplaint.status == COMPLAINT_PENDING,
            )
        )
        result.append(
            {
                "id": order.id,
                "patientName": order.patient_name,
                "hospital": order.hospital,
                "department": order.department,
                "visitAt": order.visit_at.isoformat() + "Z" if order.visit_at else None,
                "source": order.aftersale_source,
                "preStatus": order.pre_aftersale_status,
                "paymentStatus": order.payment_status,
                "settlementStatus": order.settlement_status,
                "refundCents": order.refund_cents,
                "cancelStage": order.cancel_stage,
                "hasPendingComplaint": bool(pending),
                "updatedAt": order.updated_at.isoformat() + "Z" if order.updated_at else None,
            }
        )
    return result


def list_recoveries(db: Session, status: str = "", limit: int = 100) -> list[dict]:
    stmt = (
        select(SettlementRecovery)
        .order_by(SettlementRecovery.created_at.desc())
        .limit(max(1, min(limit, 200)))
    )
    if status:
        stmt = stmt.where(SettlementRecovery.status == status)
    rows = db.scalars(stmt).all()
    return [
        {
            "id": row.id,
            "settlementId": row.settlement_id,
            "refundId": row.refund_id,
            "orderId": row.order_id,
            "providerId": row.provider_id,
            "amountCents": row.amount_cents,
            "status": row.status,
            "recoveredAt": row.recovered_at.isoformat() + "Z" if row.recovered_at else None,
            "note": row.note,
            "createdAt": row.created_at.isoformat() + "Z",
        }
        for row in rows
    ]


def recover_item(db: Session, viewer: User, recovery_id: str, payload: dict) -> dict:
    """登记追偿完成：幂等，已处理返回 409；只改追偿台账，不改原出款记录。"""
    row = db.get(SettlementRecovery, recovery_id)
    if row is None:
        raise ApiError(404, "追偿记录不存在")
    note = str(payload.get("note") or "").strip()[:200]
    from sqlalchemy import update as _update

    claimed = db.execute(
        _update(SettlementRecovery)
        .where(
            SettlementRecovery.id == recovery_id,
            SettlementRecovery.status.in_((pay.RECOVERY_PENDING, pay.RECOVERY_PARTIAL)),
        )
        .values(status=pay.RECOVERY_DONE, recovered_at=utcnow(), note=note)
    )
    if claimed.rowcount != 1:
        raise ApiError(409, "该追偿记录已处理")
    db.refresh(row)
    write_audit(
        db,
        viewer,
        "settlement.recover",
        "settlement_recovery",
        row.id,
        purpose=note or "登记追偿完成",
        detail={"amountCents": row.amount_cents},
    )
    db.commit()
    return {
        "id": row.id,
        "status": row.status,
        "amountCents": row.amount_cents,
        "recoveredAt": row.recovered_at.isoformat() + "Z" if row.recovered_at else None,
    }


def manual_refund(db: Session, viewer: User, order_id: str, payload: dict) -> dict:
    order = db.get(Order, order_id)
    if order is None:
        raise ApiError(404, "订单不存在")
    try:
        amount = int(payload.get("amountCents") or 0)
    except (TypeError, ValueError):
        raise ApiError(422, "退款金额无效") from None
    if amount <= 0:
        raise ApiError(422, "退款金额必须大于 0")
    reason = str(payload.get("reason") or "").strip()
    if len(reason) < 5:
        raise ApiError(422, "请填写退款依据")

    paid = db.scalar(
        select(func.coalesce(func.sum(pay.PaymentOrder.amount_cents), 0)).where(
            pay.PaymentOrder.order_id == order.id,
            pay.PaymentOrder.status.in_(
                (
                    pay.PAYMENT_PAID,
                    pay.PAYMENT_PARTIALLY_REFUNDED,
                    pay.PAYMENT_REFUND_PENDING,
                    pay.PAYMENT_REFUNDED,
                )
            ),
        )
    ) or 0
    refunded = db.scalar(
        select(func.coalesce(func.sum(pay.Refund.amount_cents), 0)).where(
            pay.Refund.order_id == order.id,
            pay.Refund.status == pay.PAYMENT_REFUNDED,
        )
    ) or 0
    if amount > paid - refunded:
        raise ApiError(422, "退款金额超过可退金额")

    summary = payments.refund_order_amount(db, order, amount, reason, viewer.id)
    order.refund_cents = (order.refund_cents or 0) + summary["refundedCents"]
    if summary["failedCents"] > 0:
        write_audit(
            db,
            viewer,
            "order.refund",
            "order",
            order.id,
            purpose=reason,
            result="failed",
            detail={"amountCents": amount, "failedCents": summary["failedCents"]},
        )
        db.commit()
        raise ApiError(502, "退款申请失败，请稍后重试")
    # 退款只处理资金与账本；订单是否结案由售后/投诉处理入口决定，避免跳过客服结论
    write_audit(
        db,
        viewer,
        "order.refund",
        "order",
        order.id,
        purpose=reason,
        detail={
            "amountCents": amount,
            "refundedCents": summary["refundedCents"],
            "pendingCents": summary["pendingCents"],
            "refundIds": [r.id for r in summary["refunds"]],
        },
    )
    db.commit()
    return {
        "orderId": order.id,
        "refundIds": [r.id for r in summary["refunds"]],
        "amountCents": amount,
        "refundedCents": summary["refundedCents"],
        "pendingCents": summary["pendingCents"],
        "failedCents": summary["failedCents"],
        "fullyRefunded": summary["fullyRefunded"],
        "paymentStatus": order.payment_status,
        "settlementStatus": order.settlement_status,
    }


def _settlement_order(db: Session, row: ProviderSettlement) -> Order | None:
    return db.get(Order, row.order_id)


def _is_disputed(order: Order | None) -> bool:
    if order is None:
        return False
    return order.status == states.ORDER_AFTERSALE or (
        order.settlement_status or ""
    ).startswith("PAUSED")


def record_payout(db: Session, viewer: User, settlement_id: str, payload: dict) -> dict:
    """登记实际出款（线下/网银/转账凭证）。只有登记后账本才能标记 SETTLED。"""
    row = db.get(ProviderSettlement, settlement_id)
    if row is None:
        raise ApiError(404, "结算记录不存在")
    if row.payout_status == "PAID":
        raise ApiError(409, "该结算已登记出款，不能重复登记")
    if row.status == "CANCELLED":
        raise ApiError(409, "已取消的结算不能登记出款")
    if row.status in ("PAUSED_DISPUTE", "REFUND_AFTER_PAYOUT"):
        raise ApiError(409, "该结算存在争议或出款后退款异常，不能登记出款")
    order = _settlement_order(db, row)
    if _is_disputed(order):
        raise ApiError(409, "争议订单不能登记出款")
    ref = str(payload.get("payoutRef") or "").strip()
    if len(ref) < 4:
        raise ApiError(422, "请填写出款凭证号（至少 4 位）")
    channel = str(payload.get("payoutChannel") or "offline").strip()[:32]
    row.payout_status = "PAID"
    row.payout_ref = ref[:64]
    row.payout_channel = channel
    row.paid_out_at = utcnow()
    write_audit(
        db,
        viewer,
        "settlement.payout",
        "settlement",
        row.id,
        purpose=str(payload.get("note") or "登记陪诊师出款"),
        detail={"payoutRef": row.payout_ref, "payoutChannel": channel, "netCents": row.net_cents},
    )
    db.commit()
    return {
        "id": row.id,
        "orderId": row.order_id,
        "payoutStatus": row.payout_status,
        "payoutRef": row.payout_ref,
        "paidOutAt": row.paid_out_at.isoformat() + "Z",
    }


def update_settlement(db: Session, viewer: User, settlement_id: str, payload: dict) -> dict:
    row = db.get(ProviderSettlement, settlement_id)
    if row is None:
        raise ApiError(404, "结算记录不存在")
    status = str(payload.get("status") or "").upper()
    if status not in SETTLEMENT_STATUSES:
        raise ApiError(422, "结算状态无效")
    order = _settlement_order(db, row)
    if status == "SETTLED":
        if row.payout_status != "PAID":
            raise ApiError(409, "尚未登记实际出款，不能标记已结算")
        if _is_disputed(order):
            raise ApiError(409, "争议订单不能结算")
        if row.status == "REFUND_AFTER_PAYOUT":
            raise ApiError(409, "出款后发生退款，需财务异常处理，不能标记已结算")
    if status == "CANCELLED" and row.payout_status == "PAID":
        raise ApiError(409, "已登记出款的结算不能取消")
    row.status = status
    write_audit(
        db,
        viewer,
        "settlement.status",
        "settlement",
        row.id,
        detail={"status": status},
    )
    db.commit()
    return {
        "id": row.id,
        "orderId": row.order_id,
        "status": row.status,
        "payoutStatus": row.payout_status,
        "netCents": row.net_cents,
    }


def list_settlements(db: Session, status: str = "", limit: int = 50) -> list[dict]:
    stmt = (
        select(ProviderSettlement)
        .order_by(ProviderSettlement.initiated_at.desc())
        .limit(max(1, min(limit, 200)))
    )
    if status:
        stmt = stmt.where(ProviderSettlement.status == status)
    rows = db.scalars(stmt).all()
    return [
        {
            "id": row.id,
            "orderId": row.order_id,
            "providerId": row.provider_id,
            "grossCents": row.gross_cents,
            "commissionCents": row.commission_cents,
            "netCents": row.net_cents,
            "status": row.status,
            "payoutStatus": row.payout_status,
            "payoutRef": row.payout_ref,
            "payoutChannel": row.payout_channel,
            "paidOutAt": row.paid_out_at.isoformat() + "Z" if row.paid_out_at else None,
            "initiatedAt": row.initiated_at.isoformat() + "Z",
        }
        for row in rows
    ]


def list_audit_logs(db: Session, limit: int = 100) -> list[dict]:
    rows = db.scalars(
        select(AuditLog).order_by(AuditLog.created_at.desc()).limit(max(1, min(limit, 500)))
    ).all()
    return [
        {
            "id": row.id,
            "actorId": row.actor_id,
            "actorRole": row.actor_role,
            "action": row.action,
            "resourceType": row.resource_type,
            "resourceId": row.resource_id,
            "purpose": row.purpose,
            "result": row.result,
            "createdAt": row.created_at.isoformat() + "Z",
        }
        for row in rows
    ]


def list_complaints(db: Session, status: str = "", limit: int = 50) -> list[dict]:
    stmt = (
        select(OrderComplaint)
        .order_by(OrderComplaint.created_at.desc())
        .limit(max(1, min(limit, 200)))
    )
    if status:
        stmt = stmt.where(OrderComplaint.status == status)
    rows = db.scalars(stmt).all()
    return [
        {
            "id": row.id,
            "orderId": row.order_id,
            "applicantId": row.applicant_id,
            "complaintType": row.complaint_type,
            "description": row.description,
            "status": row.status,
            "result": row.result,
            "createdAt": row.created_at.isoformat() + "Z",
        }
        for row in rows
    ]
