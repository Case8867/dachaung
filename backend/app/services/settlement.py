"""陪诊师结算（手册 §10.4、§16）。

M7.2.5 统一口径：
    可结算金额 = 已支付金额 − 已成功退款金额
- 已支付：payment_orders 中到达过 PAID 的自付/代付/升级支付；
- 已成功退款：refunds.status = REFUNDED（REFUND_PENDING/FAILED 不计入）；
- 有退款处理中时暂停结算，避免先结算后退款；
- 结算生成/重算都不得低于 0；已登记实际出款后退款只做财务异常标记，不伪造账本回滚。
"""

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import states
from app.core.security import new_id, utcnow
from app.models import CommissionRule, Order, PaymentOrder, ProviderSettlement, Refund
from app.models import payment as pay
from app.services.pricing import active_commission

# 曾经支付成功过的支付单（含已退款），用于计算"已支付总额"
_PAID_STATUSES = (
    pay.PAYMENT_PAID,
    pay.PAYMENT_PARTIALLY_REFUNDED,
    pay.PAYMENT_REFUND_PENDING,
    pay.PAYMENT_REFUNDED,
)


def payable_totals(db: Session, order: Order) -> tuple[int, int, int]:
    """返回 (已支付总额, 已成功退款总额, 可结算金额)，单位分。"""
    paid_total = int(
        db.scalar(
            select(func.coalesce(func.sum(PaymentOrder.amount_cents), 0)).where(
                PaymentOrder.order_id == order.id,
                PaymentOrder.status.in_(_PAID_STATUSES),
            )
        )
        or 0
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
    return paid_total, refunded_total, max(paid_total - refunded_total, 0)


def _has_pending_refund(db: Session, order: Order) -> bool:
    return bool(
        db.scalar(
            select(Refund.id).where(
                Refund.order_id == order.id,
                Refund.status == pay.PAYMENT_REFUND_PENDING,
            ).limit(1)
        )
    )


def _resolve_rate(db: Session, settlement: ProviderSettlement | None) -> tuple[int, str]:
    rule_id = settlement.commission_rule_id if settlement else ""
    if rule_id:
        rule = db.get(CommissionRule, rule_id)
        if rule is not None:
            return rule.rate_bp, rule.id
    rule = active_commission(db)
    if rule is None:
        return 0, ""
    return rule.rate_bp, rule.id


def _apply_amounts(
    db: Session,
    order: Order,
    settlement: ProviderSettlement,
    gross: int,
    refunded_total: int,
) -> ProviderSettlement:
    """按最新可结算金额重算账本；已出款的只标记异常，不回滚。"""
    if settlement.payout_status == "PAID":
        if settlement.gross_cents != gross:
            settlement.status = "REFUND_AFTER_PAYOUT"
            order.settlement_status = "REFUND_AFTER_PAYOUT"
        return settlement

    rate_bp, rule_id = _resolve_rate(db, settlement)
    if rule_id:
        settlement.commission_rule_id = rule_id
    gross = max(gross, 0)
    commission = gross * rate_bp // 10000
    settlement.gross_cents = gross
    settlement.commission_cents = commission
    settlement.net_cents = gross - commission
    settlement.refunded_cents = refunded_total
    if gross <= 0:
        settlement.status = "CANCELLED"
        order.settlement_status = "CANCELLED"
    else:
        if settlement.status != "SETTLED":
            settlement.status = "INITIATED"
        order.settlement_status = "SETTLEMENT_INITIATED"
    # 争议未结案时保持暂停，不因退款重算把争议订单"放行"
    if order.status == states.ORDER_AFTERSALE:
        settlement.status = "PAUSED_DISPUTE"
        order.settlement_status = "PAUSED_DISPUTE"
    return settlement


def settle_on_completion(db: Session, order: Order) -> ProviderSettlement | None:
    existing = db.scalar(
        select(ProviderSettlement).where(ProviderSettlement.order_id == order.id)
    )
    # 争议/售后订单不得生成或继续结算
    if order.status == states.ORDER_AFTERSALE or (order.settlement_status or "").startswith(
        "PAUSED"
    ):
        order.settlement_status = order.settlement_status or "SETTLEMENT_BLOCKED"
        return existing

    if not order.guide_id:
        order.settlement_status = "SETTLEMENT_BLOCKED"
        return existing
    if _has_pending_refund(db, order):
        # 退款处理中：暂不结算，待退款确认后再重算
        order.settlement_status = "SETTLEMENT_BLOCKED"
        return existing

    _, refunded_total, gross = payable_totals(db, order)
    if existing is not None:
        return _apply_amounts(db, order, existing, gross, refunded_total)

    if gross <= 0:
        order.settlement_status = "CANCELLED"
        return None

    rule = active_commission(db)
    if rule is None:
        # 抽成比例未配置：暂停结算，等运营配置后重算
        order.settlement_status = "SETTLEMENT_BLOCKED"
        return None
    commission = gross * rule.rate_bp // 10000
    settlement = ProviderSettlement(
        id=new_id("settle"),
        order_id=order.id,
        provider_id=order.guide_id,
        gross_cents=gross,
        commission_cents=commission,
        net_cents=gross - commission,
        commission_rule_id=rule.id,
        refunded_cents=refunded_total,
        status="INITIATED",
        # 内部应付账本：真实出款必须由财务另行登记，不在这里假定已到账
        payout_status="UNPAID",
        initiated_at=utcnow(),
    )
    try:
        # 唯一约束 order_id 兜底：并发结算时只保留一条
        with db.begin_nested():
            db.add(settlement)
            db.flush()
    except IntegrityError:
        return db.scalar(
            select(ProviderSettlement).where(ProviderSettlement.order_id == order.id)
        )
    order.settlement_status = "SETTLEMENT_INITIATED"
    return settlement


def recalculate_for_refund(db: Session, order: Order) -> ProviderSettlement | None:
    """退款成功后重算可结算金额（不影响已出款订单，只标记财务异常）。"""
    settlement = db.scalar(
        select(ProviderSettlement).where(ProviderSettlement.order_id == order.id)
    )
    if settlement is None:
        return None
    _, refunded_total, gross = payable_totals(db, order)
    return _apply_amounts(db, order, settlement, gross, refunded_total)


def pause_for_dispute(db: Session, order: Order) -> None:
    """订单进入售后/投诉：仅暂停未出款结算；已出款保持事实，不覆盖其状态。"""
    settlement = db.scalar(
        select(ProviderSettlement).where(ProviderSettlement.order_id == order.id)
    )
    order.settlement_status = "PAUSED_DISPUTE"
    if settlement is not None and settlement.payout_status != "PAID":
        settlement.status = "PAUSED_DISPUTE"


def resume_after_dispute(db: Session, order: Order) -> None:
    """投诉不成立/继续履约：恢复结算并重算；已出款绝不重置为待结算。"""
    settlement = db.scalar(
        select(ProviderSettlement).where(ProviderSettlement.order_id == order.id)
    )
    if settlement is None:
        if order.settlement_status.startswith("PAUSED"):
            order.settlement_status = ""
        return
    if settlement.payout_status == "PAID":
        # 已出款：保留 SETTLED / REFUND_AFTER_PAYOUT 等事实状态
        if settlement.status == "PAUSED_DISPUTE":
            settlement.status = "INITIATED"
        order.settlement_status = (
            "REFUND_AFTER_PAYOUT"
            if settlement.status == "REFUND_AFTER_PAYOUT"
            else ("SETTLED" if settlement.status == "SETTLED" else "SETTLEMENT_INITIATED")
        )
        return
    _, refunded_total, gross = payable_totals(db, order)
    _apply_amounts(db, order, settlement, gross, refunded_total)


def record_recoveries_for_refunds(db: Session, order: Order, refunds) -> None:
    """已出款结算发生退款：按陪诊师净额比例生成追偿台账（幂等，不改原账本）。"""
    settlement = db.scalar(
        select(ProviderSettlement).where(ProviderSettlement.order_id == order.id)
    )
    if settlement is None or settlement.payout_status != "PAID":
        return
    gross = int(settlement.gross_cents or 0)
    net = int(settlement.net_cents or 0)
    if gross <= 0:
        return
    created = False
    for refund in refunds or []:
        if refund.status != pay.PAYMENT_REFUNDED:
            continue
        clawback = int(refund.amount_cents or 0) * net // gross
        if clawback <= 0:
            continue
        exists = db.scalar(
            select(pay.SettlementRecovery.id).where(
                pay.SettlementRecovery.settlement_id == settlement.id,
                pay.SettlementRecovery.refund_id == refund.id,
            )
        )
        if exists:
            continue
        item = pay.SettlementRecovery(
            id=new_id("recover"),
            settlement_id=settlement.id,
            refund_id=refund.id,
            order_id=order.id,
            provider_id=settlement.provider_id,
            amount_cents=clawback,
            status=pay.RECOVERY_PENDING,
        )
        try:
            with db.begin_nested():
                db.add(item)
                db.flush()
            created = True
        except IntegrityError:
            continue
    if created or settlement.status == "REFUND_AFTER_PAYOUT":
        settlement.status = "REFUND_AFTER_PAYOUT"
        order.settlement_status = "REFUND_AFTER_PAYOUT"


def cancel_for_order(db: Session, order: Order) -> None:
    """订单以取消结案：未出款结算作废；已出款标记财务异常，不伪造回滚。"""
    settlement = db.scalar(
        select(ProviderSettlement).where(ProviderSettlement.order_id == order.id)
    )
    if settlement is None:
        return
    if settlement.payout_status == "PAID":
        settlement.status = "REFUND_AFTER_PAYOUT"
        order.settlement_status = "REFUND_AFTER_PAYOUT"
    else:
        settlement.status = "CANCELLED"
        order.settlement_status = "CANCELLED"


def list_settlements(db: Session, provider_id: str) -> list[ProviderSettlement]:
    return list(
        db.scalars(
            select(ProviderSettlement)
            .where(ProviderSettlement.provider_id == provider_id)
            .order_by(ProviderSettlement.created_at.desc())
        ).all()
    )
