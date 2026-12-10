"""支付、家属代付、退款与超时关闭（手册 §8.3–8.5、§10、§21.3）。

约定：
- 支付结果只认服务端回调/查单，客户端"支付成功"仅用于跳转；
- 幂等靠业务唯一键（`idempotency_key`、`merchant_trade_no`、`payment_callbacks.channel+trade_no`）；
- 订单关闭后到达的成功回调记为 late 并自动转退款，不复活订单。
"""

import hashlib
import json
import secrets
from datetime import timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import permissions, states
from app.core.config import get_settings
from app.core.database import supports_row_locks
from app.core.responses import ApiError
from app.core.security import new_id, utcnow
from app.models import Order, OrderEvent, Refund, User
from app.models import payment as pay
from app.models.payment import REFUND_FAILED, REFUND_REQUESTED
from app.services import payment_channel
from app.services.order_state import transition, try_transition


def _channel():
    return payment_channel.get_channel()


def _require_order_payer(db: Session, viewer: User, order: Order, payment_type: str) -> str:
    if payment_type == pay.PAYMENT_FAMILY:
        permissions.require_permission(
            db, viewer, order.patient_id, permissions.ORDER_PAY, "未被授权为该订单代付"
        )
        return viewer.id
    if order.owner_id != viewer.id:
        raise ApiError(403, "仅下单人可支付该订单")
    return viewer.id


def payment_payload(payment: pay.PaymentOrder, prepay: dict) -> dict:
    return {
        "paymentId": payment.id,
        "status": payment.status,
        "amountCents": payment.amount_cents,
        "paymentType": payment.payment_type,
        "channel": payment.channel,
        "merchantTradeNo": payment.merchant_trade_no,
        "mock": bool(prepay.get("mock")),
        "payParams": prepay.get("payParams"),
        "mockCallback": prepay.get("mockCallback"),
    }


def create_payment(
    db: Session,
    viewer: User,
    order: Order,
    payment_type: str = pay.PAYMENT_SELF,
    payer_id: str = "",
    amount_cents: int | None = None,
) -> tuple[pay.PaymentOrder, dict]:
    if payment_type == pay.PAYMENT_UPGRADE:
        # 升级差价：订单已支付并进入履约后仍可支付差价
        if order.status not in (
            states.ORDER_WAIT_SERVICE,
            states.ORDER_IN_SERVICE,
            states.ORDER_PENDING_CONFIRM,
        ):
            raise ApiError(409, "当前订单状态不可支付升级差价")
    else:
        if order.status != states.ORDER_WAIT_PAYMENT:
            raise ApiError(409, "当前订单状态不可支付")
        if order.payment_status == pay.PAYMENT_PAID:
            raise ApiError(409, "订单已支付")
    payer_user_id = payer_id or _require_order_payer(db, viewer, order, payment_type)

    idempotency_key = f"{order.id}:{payment_type}:{payer_user_id}"
    existing = db.scalar(
        select(pay.PaymentOrder).where(pay.PaymentOrder.idempotency_key == idempotency_key)
    )
    if existing is not None:
        if existing.status == pay.PAYMENT_PAID:
            raise ApiError(409, "订单已支付")
        if existing.status in (pay.PAYMENT_UNPAID, pay.PAYMENT_PAYING, pay.PAYMENT_PAY_FAILED):
            channel = _channel()
            prepay = channel.create_prepay(existing)
            existing.status = pay.PAYMENT_PAYING
            db.commit()
            return existing, prepay

    channel = _channel()
    payment = pay.PaymentOrder(
        id=new_id("pay"),
        order_id=order.id,
        payer_user_id=payer_user_id,
        payment_type=payment_type,
        amount_cents=amount_cents
        if amount_cents is not None
        else order.amount_cents + (
            order.upgrade_amount_cents if payment_type == pay.PAYMENT_UPGRADE else 0
        ),
        channel=channel.name,
        merchant_trade_no="amc" + secrets.token_hex(10),
        idempotency_key=idempotency_key,
        status=pay.PAYMENT_PAYING,
        expires_at=order.pay_deadline_at,
    )
    db.add(payment)
    db.flush()
    prepay = channel.create_prepay(payment)
    payment.prepay_json = prepay
    db.commit()
    return payment, prepay


def pay_order(db: Session, viewer: User, order: Order) -> dict:
    payment, prepay = create_payment(db, viewer, order, pay.PAYMENT_SELF)
    return payment_payload(payment, prepay)


def payment_status(db: Session, viewer: User, order: Order) -> dict:
    if order.owner_id != viewer.id and not permissions.has_permission(
        db, viewer, order.patient_id, permissions.ORDER_PAY
    ):
        raise ApiError(403, "无权查看该订单支付状态")
    payment = db.scalar(
        select(pay.PaymentOrder)
        .where(pay.PaymentOrder.order_id == order.id)
        .order_by(pay.PaymentOrder.created_at.desc())
    )
    effective = order.payment_status
    if payment is not None and order.payment_status in (
        pay.PAYMENT_UNPAID,
        pay.PAYMENT_PAY_FAILED,
    ):
        effective = payment.status
    return {
        "orderStatus": order.status,
        "paymentStatus": effective,
        "amountCents": order.amount_cents,
        "payDeadlineAt": order.pay_deadline_at.isoformat() + "Z"
        if order.pay_deadline_at
        else None,
        "paymentId": payment.id if payment else "",
        "paidAt": payment.paid_at.isoformat() + "Z" if payment and payment.paid_at else None,
        "remainingSeconds": max(
            0,
            int((order.pay_deadline_at - utcnow()).total_seconds())
            if order.pay_deadline_at
            else 0,
        ),
    }


def create_family_request(
    db: Session, viewer: User, order: Order, payer_user_id: str
) -> dict:
    if order.owner_id != viewer.id:
        raise ApiError(403, "仅下单人可发起代付")
    if order.status != states.ORDER_WAIT_PAYMENT:
        raise ApiError(409, "当前订单状态不可代付")
    settings = get_settings()
    payer = db.get(User, payer_user_id or "")
    if payer is None or payer.role != "user":
        raise ApiError(404, "代付账号不存在")
    permissions.require_permission(
        db, payer, order.patient_id, permissions.ORDER_PAY, "该家属未获得订单代付权限"
    )
    # 同一订单只保留一条待支付请求，重新选择付款人即作废旧请求
    stale = db.scalars(
        select(pay.FamilyPaymentRequest).where(
            pay.FamilyPaymentRequest.order_id == order.id,
            pay.FamilyPaymentRequest.status == pay.REQUEST_PENDING,
        )
    ).all()
    for row in stale:
        row.status = pay.REQUEST_CANCELLED
    request = pay.FamilyPaymentRequest(
        id=new_id("famipay"),
        order_id=order.id,
        requester_user_id=viewer.id,
        payer_user_id=payer.id,
        amount_cents=order.amount_cents,
        status=pay.REQUEST_PENDING,
        expires_at=utcnow() + timedelta(minutes=settings.family_pay_request_minutes),
    )
    db.add(request)
    db.commit()
    return {
        "id": request.id,
        "orderId": order.id,
        "payerUserId": payer.id,
        "payerName": payer.name,
        "amountCents": request.amount_cents,
        "status": request.status,
        "expiresAt": request.expires_at.isoformat() + "Z",
    }


def pay_family_request(db: Session, viewer: User, request_id: str) -> dict:
    request = db.get(pay.FamilyPaymentRequest, request_id)
    if request is None:
        raise ApiError(404, "代付请求不存在")
    if request.payer_user_id != viewer.id:
        raise ApiError(403, "仅指定家属可支付该请求")
    if request.status != pay.REQUEST_PENDING:
        raise ApiError(409, "代付请求已失效")
    if request.expires_at <= utcnow():
        request.status = pay.REQUEST_EXPIRED
        db.commit()
        raise ApiError(409, "代付请求已超时，请重新发起")
    order = db.get(Order, request.order_id)
    if order is None:
        raise ApiError(404, "订单不存在")
    payment, prepay = create_payment(db, viewer, order, pay.PAYMENT_FAMILY, viewer.id)
    return payment_payload(payment, prepay)


def _mark_paid(db: Session, payment: pay.PaymentOrder, order: Order) -> None:
    payment.status = pay.PAYMENT_PAID
    payment.paid_at = utcnow()
    if payment.payment_type == pay.PAYMENT_UPGRADE:
        # 差价支付：套餐升级，不改主状态与支付状态
        from app.services.upgrade import apply_upgrade

        apply_upgrade(db, order, payment.amount_cents)
        return
    if order.status == states.ORDER_WAIT_PAYMENT:
        transition(
            db,
            order,
            states.ORDER_WAIT_SERVICE,
            values={
                "payment_status": pay.PAYMENT_PAID,
                "paid_at": payment.paid_at,
            },
        )
        db.add(
            OrderEvent(
                id=new_id("event"),
                order_id=order.id,
                title="支付成功，等待陪诊师履约",
                by_name="系统",
                event_type="payment_paid",
                source="system",
            )
        )
    else:
        # 迟到支付/已关闭订单：只落支付状态，不改主状态（后续转退款）
        order.payment_status = pay.PAYMENT_PAID
        order.paid_at = payment.paid_at
    pending_request = db.scalar(
        select(pay.FamilyPaymentRequest).where(
            pay.FamilyPaymentRequest.order_id == order.id,
            pay.FamilyPaymentRequest.status == pay.REQUEST_PENDING,
        )
    )
    if pending_request is not None:
        pending_request.status = pay.REQUEST_PAID
        pending_request.paid_at = payment.paid_at


def _refunded_total(db: Session, payment_id: str, lock: bool = False) -> int:
    """已退 + 处理中的金额，用于可退余额校验（防止并发/重复退款）。

    MySQL REPEATABLE READ 下普通 SELECT 会读事务开始时的快照；这里在锁住支付单后
    用 `FOR UPDATE` 读退款行，确保看到其他事务刚提交的退款，避免重复退款。
    """
    stmt = select(Refund).where(
        Refund.payment_id == payment_id,
        Refund.status.in_(
            (REFUND_REQUESTED, pay.PAYMENT_REFUND_PENDING, pay.PAYMENT_REFUNDED)
        ),
    )
    if lock and supports_row_locks(db):
        stmt = stmt.with_for_update()
    rows = db.scalars(stmt).all()
    return sum(int(row.amount_cents or 0) for row in rows)


def _refund_late_payment(db: Session, payment: pay.PaymentOrder, order: Order, reason: str) -> None:
    refund_order_amount(db, order, payment.amount_cents, reason)


def _paid_payments(db: Session, order: Order, lock: bool = False) -> list[pay.PaymentOrder]:
    """订单下仍有可退余额的成功支付记录（含升级差价）。"""
    stmt = (
        select(pay.PaymentOrder)
        .where(
            pay.PaymentOrder.order_id == order.id,
            pay.PaymentOrder.status.in_(
                (pay.PAYMENT_PAID, pay.PAYMENT_PARTIALLY_REFUNDED)
            ),
        )
        .order_by(pay.PaymentOrder.created_at)
    )
    if lock and supports_row_locks(db):
        stmt = stmt.with_for_update()
    return list(db.scalars(stmt).all())


def _successful_refunded(db: Session, payment_id: str) -> int:
    rows = db.scalars(
        select(Refund.amount_cents).where(
            Refund.payment_id == payment_id,
            Refund.status == pay.PAYMENT_REFUNDED,
        )
    ).all()
    return sum(int(x or 0) for x in rows)


def _sync_order_payment_status(db: Session, order: Order) -> None:
    """根据支付单与成功退款汇总订单支付状态，不凭订单金额推断。"""
    payments = db.scalars(
        select(pay.PaymentOrder).where(pay.PaymentOrder.order_id == order.id)
    ).all()
    paid_total = sum(
        int(p.amount_cents or 0)
        for p in payments
        if p.status
        in (
            pay.PAYMENT_PAID,
            pay.PAYMENT_PARTIALLY_REFUNDED,
            pay.PAYMENT_REFUND_PENDING,
            pay.PAYMENT_REFUNDED,
        )
    )
    refunded_total = int(
        db.scalar(
            select(func.coalesce(func.sum(Refund.amount_cents), 0)).where(
                Refund.order_id == order.id,
                Refund.status == pay.PAYMENT_REFUNDED,
            )
        )
        or 0
    )
    pending_total = int(
        db.scalar(
            select(func.coalesce(func.sum(Refund.amount_cents), 0)).where(
                Refund.order_id == order.id,
                Refund.status.in_((REFUND_REQUESTED, pay.PAYMENT_REFUND_PENDING)),
            )
        )
        or 0
    )
    if pending_total > 0 and refunded_total < paid_total:
        order.payment_status = pay.PAYMENT_REFUND_PENDING
    elif paid_total > 0 and refunded_total >= paid_total:
        order.payment_status = pay.PAYMENT_REFUNDED
    elif refunded_total > 0:
        order.payment_status = pay.PAYMENT_PARTIALLY_REFUNDED
    elif paid_total > 0:
        order.payment_status = pay.PAYMENT_PAID


def _refund_one(
    db: Session,
    order: Order,
    payment: pay.PaymentOrder,
    amount_cents: int,
    reason: str,
    operator_id: str,
) -> Refund:
    refund = Refund(
        id=new_id("refund"),
        order_id=order.id,
        payment_id=payment.id,
        amount_cents=amount_cents,
        reason=reason,
        status=REFUND_REQUESTED,
        operator_id=operator_id,
    )
    db.add(refund)
    db.flush()
    channel = _channel()
    try:
        result = channel.refund(payment, amount_cents)
    except Exception as exc:  # 渠道异常：记录失败，不改变支付状态
        refund.status = REFUND_FAILED
        refund.failure_reason = f"{type(exc).__name__}: {exc}"[:200]
        return refund

    status = str(result.get("status") or "SUCCESS").upper()
    refund.channel_refund_no = result.get("refundNo", "")
    refund.channel_refund_id = result.get("refundId", "")
    if status != "SUCCESS":
        refund.status = pay.PAYMENT_REFUND_PENDING
        payment.status = pay.PAYMENT_REFUND_PENDING
        return refund

    refund.status = pay.PAYMENT_REFUNDED
    refund.confirmed_at = utcnow()
    db.flush()
    cumulative = _successful_refunded(db, payment.id)
    payment.status = (
        pay.PAYMENT_REFUNDED
        if cumulative >= payment.amount_cents
        else pay.PAYMENT_PARTIALLY_REFUNDED
    )
    return refund


def refund_order_amount(
    db: Session,
    order: Order,
    amount_cents: int,
    reason: str,
    operator_id: str = "",
) -> dict:
    """按订单总金额退款，自动分配到各笔成功支付（含升级差价）。

    每笔退款独立记录并关联其支付单；金额以整数分计；返回退款进度汇总。
    """
    db.flush()  # 先落库此前对支付状态的修改，避免读到旧值
    if amount_cents <= 0:
        raise ApiError(422, "退款金额必须大于 0")
    payments = _paid_payments(db, order, lock=True)
    remaining_total = sum(
        max(int(p.amount_cents) - _refunded_total(db, p.id, lock=True), 0)
        for p in payments
    )
    if amount_cents > remaining_total:
        raise ApiError(422, "退款金额超过可退余额")

    left = amount_cents
    refunds: list[Refund] = []
    for payment in payments:
        if left <= 0:
            break
        remaining = max(int(payment.amount_cents) - _refunded_total(db, payment.id, lock=True), 0)
        if remaining <= 0:
            continue
        take = min(left, remaining)
        refunds.append(_refund_one(db, order, payment, take, reason, operator_id))
        left -= take

    db.flush()
    _sync_order_payment_status(db, order)
    from app.services import settlement as settlement_service

    settlement_service.recalculate_for_refund(db, order)
    settlement_service.record_recoveries_for_refunds(db, order, refunds)
    return _refund_summary(db, order, refunds)


def refund_order_full(
    db: Session, order: Order, reason: str, operator_id: str = ""
) -> dict:
    """退还订单全部成功支付记录的剩余可退金额（含升级差价）。"""
    payments = _paid_payments(db, order, lock=True)
    remaining_total = sum(
        max(int(p.amount_cents) - _refunded_total(db, p.id, lock=True), 0)
        for p in payments
    )
    if remaining_total <= 0:
        db.flush()
        _sync_order_payment_status(db, order)
        return _refund_summary(db, order, [])
    return refund_order_amount(db, order, remaining_total, reason, operator_id)


def _refund_summary(db: Session, order: Order, refunds: list[Refund]) -> dict:
    requested = sum(int(r.amount_cents or 0) for r in refunds)
    refunded = sum(
        int(r.amount_cents or 0) for r in refunds if r.status == pay.PAYMENT_REFUNDED
    )
    pending = sum(
        int(r.amount_cents or 0)
        for r in refunds
        if r.status in (REFUND_REQUESTED, pay.PAYMENT_REFUND_PENDING)
    )
    failed = sum(
        int(r.amount_cents or 0) for r in refunds if r.status == REFUND_FAILED
    )
    payments = db.scalars(
        select(pay.PaymentOrder).where(pay.PaymentOrder.order_id == order.id)
    ).all()
    paid_total = sum(
        int(p.amount_cents or 0)
        for p in payments
        if p.status
        in (
            pay.PAYMENT_PAID,
            pay.PAYMENT_PARTIALLY_REFUNDED,
            pay.PAYMENT_REFUND_PENDING,
            pay.PAYMENT_REFUNDED,
        )
    )
    refunded_total = int(
        db.scalar(
            select(func.coalesce(func.sum(Refund.amount_cents), 0)).where(
                Refund.order_id == order.id,
                Refund.status == pay.PAYMENT_REFUNDED,
            )
        )
        or 0
    )
    fully = (
        paid_total > 0
        and refunded_total >= paid_total
        and pending == 0
        and failed == 0
    )
    return {
        "orderId": order.id,
        "refunds": refunds,
        "requestedCents": requested,
        "refundedCents": refunded,
        "pendingCents": pending,
        "failedCents": failed,
        "paidTotalCents": paid_total,
        "refundedTotalCents": refunded_total,
        "fullyRefunded": fully,
        "paymentStatus": order.payment_status,
    }


def refund_order(
    db: Session, order: Order, amount_cents: int, reason: str, operator_id: str = ""
) -> Refund | None:
    """兼容单笔调用方：委托到按支付单分配的实现，返回第一笔退款。"""
    summary = refund_order_amount(db, order, amount_cents, reason, operator_id)
    refunds = summary["refunds"]
    return refunds[0] if refunds else None


def handle_callback(
    db: Session, channel_name: str, payload: dict, viewer: User | None = None
) -> dict:
    settings = get_settings()
    if channel_name != settings.payment_channel:
        raise ApiError(422, "支付通道不匹配")
    if channel_name == "mock":
        # Mock 支付只允许本地/测试环境，且必须由订单本人或持代付授权的家属确认
        if settings.app_env == "production":
            raise ApiError(403, "生产环境禁止 Mock 支付")
        if viewer is None:
            raise ApiError(401, "请先登录后再确认 Mock 支付")
    channel = _channel()
    if not channel.verify_callback(payload):
        raise ApiError(400, "回调验签失败")

    merchant_trade_no = str(payload.get("merchantTradeNo") or "")
    trade_no = str(payload.get("tradeNo") or "")
    amount_cents = int(payload.get("amountCents") or 0)
    result_status = str(payload.get("status") or "SUCCESS").upper()
    if not merchant_trade_no or not trade_no:
        raise ApiError(422, "回调缺少交易号")

    stmt = select(pay.PaymentOrder).where(
        pay.PaymentOrder.merchant_trade_no == merchant_trade_no
    )
    if supports_row_locks(db):
        # 同一笔支付并发回调：锁住支付单，后到的事务等前一个提交后再判重
        stmt = stmt.with_for_update()
    payment = db.scalar(stmt)
    if payment is None:
        raise ApiError(404, "支付单不存在")
    if payment.amount_cents != amount_cents:
        raise ApiError(422, "回调金额与支付单不一致")

    duplicate = db.scalar(
        select(pay.PaymentCallback).where(
            pay.PaymentCallback.channel == channel_name,
            pay.PaymentCallback.trade_no == trade_no,
        )
    )
    if duplicate is not None:
        return {"handled": True, "duplicate": True}

    order = db.get(Order, payment.order_id)
    if order is None:
        raise ApiError(404, "订单不存在")
    if channel_name == "mock":
        allowed = order.owner_id == viewer.id or permissions.has_permission(
            db, viewer, order.patient_id, permissions.ORDER_PAY
        )
        if not allowed:
            raise ApiError(403, "无权确认该订单支付")

    callback = pay.PaymentCallback(
        id=new_id("callback"),
        channel=channel_name,
        trade_no=trade_no,
        merchant_trade_no=merchant_trade_no,
        body_hash=hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
        verified=True,
        raw_status=result_status,
        handled_at=utcnow(),
    )
    db.add(callback)
    try:
        db.flush()
    except IntegrityError:
        # 并发回调同时通过了上面的查重：唯一约束兜底，按重复回调处理
        db.rollback()
        return {"handled": True, "duplicate": True}

    if result_status != "SUCCESS":
        payment.status = pay.PAYMENT_PAY_FAILED
        db.commit()
        return {"handled": True, "paid": False}

    if payment.status == pay.PAYMENT_PAID:
        db.commit()
        return {"handled": True, "duplicate": True}

    if order.status in (states.ORDER_CANCELLED,) or order.status == states.ORDER_COMPLETED:
        callback.late = True
        _mark_paid(db, payment, order)
        _refund_late_payment(db, payment, order, "订单已关闭后的迟到支付")
        db.commit()
        return {"handled": True, "paid": True, "late": True}

    _mark_paid(db, payment, order)
    db.commit()
    return {"handled": True, "paid": True}


def close_expired_orders(db: Session, now=None) -> int:
    """接单后超过 2 小时未支付 → 关闭订单并释放陪诊师（手册 §8.3）。"""
    moment = now or utcnow()
    rows = db.scalars(
        select(Order).where(
            Order.status == states.ORDER_WAIT_PAYMENT,
            Order.payment_status != pay.PAYMENT_PAID,
            Order.pay_deadline_at.is_not(None),
            Order.pay_deadline_at <= moment,
        )
    ).all()
    closed = 0
    for order in rows:
        # 条件更新：与支付回调并发时，只有仍在"待支付且未付"的订单会被关闭
        if not try_transition(
            db,
            order,
            states.ORDER_CANCELLED,
            allowed_from=(states.ORDER_WAIT_PAYMENT,),
            extra_conditions=(Order.payment_status != pay.PAYMENT_PAID,),
            values={"settlement_status": "CLOSED_UNPAID"},
        ):
            continue
        closed += 1
        db.add(
            OrderEvent(
                id=new_id("event"),
                order_id=order.id,
                title="超时未支付，订单已关闭",
                by_name="系统",
                event_type="payment_timeout",
                source="system",
            )
        )
        pending = db.scalars(
            select(pay.FamilyPaymentRequest).where(
                pay.FamilyPaymentRequest.order_id == order.id,
                pay.FamilyPaymentRequest.status == pay.REQUEST_PENDING,
            )
        ).all()
        for request in pending:
            request.status = pay.REQUEST_EXPIRED
    if closed:
        db.commit()
    return closed


def expire_family_requests(db: Session, now=None) -> int:
    moment = now or utcnow()
    rows = db.scalars(
        select(pay.FamilyPaymentRequest).where(
            pay.FamilyPaymentRequest.status == pay.REQUEST_PENDING,
            pay.FamilyPaymentRequest.expires_at <= moment,
        )
    ).all()
    for request in rows:
        request.status = pay.REQUEST_EXPIRED
    if rows:
        db.commit()
    return len(rows)


def list_payments(db: Session, order: Order) -> list[dict]:
    rows = db.scalars(
        select(pay.PaymentOrder)
        .where(pay.PaymentOrder.order_id == order.id)
        .order_by(pay.PaymentOrder.created_at)
    ).all()
    return [
        {
            "id": row.id,
            "paymentType": row.payment_type,
            "amountCents": row.amount_cents,
            "status": row.status,
            "channel": row.channel,
            "paidAt": row.paid_at.isoformat() + "Z" if row.paid_at else None,
        }
        for row in rows
    ]


def pending_family_request(db: Session, order: Order) -> dict | None:
    row = db.scalar(
        select(pay.FamilyPaymentRequest).where(
            pay.FamilyPaymentRequest.order_id == order.id,
            pay.FamilyPaymentRequest.status == pay.REQUEST_PENDING,
            or_(
                pay.FamilyPaymentRequest.expires_at.is_(None),
                pay.FamilyPaymentRequest.expires_at > utcnow(),
            ),
        )
    )
    if row is None:
        return None
    payer = db.get(User, row.payer_user_id)
    return {
        "id": row.id,
        "payerUserId": row.payer_user_id,
        "payerName": payer.name if payer else "",
        "amountCents": row.amount_cents,
        "expiresAt": row.expires_at.isoformat() + "Z",
    }
