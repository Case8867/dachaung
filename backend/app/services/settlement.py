"""陪诊师结算（手册 §10.4、§16）。

订单完成即生成一条结算记录；抽成比例来自版本化的 `commission_rules`，
未配置时结算挂起（`SETTLEMENT_BLOCKED`），不得用默认比例。
"""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import states
from app.core.security import new_id, utcnow
from app.models import Order, ProviderSettlement
from app.models.payment import PAYMENT_PAID
from app.services.pricing import active_commission


def settle_on_completion(db: Session, order: Order) -> ProviderSettlement | None:
    existing = db.scalar(
        select(ProviderSettlement).where(ProviderSettlement.order_id == order.id)
    )
    if existing is not None:
        return existing
    # 争议/售后订单不得生成或继续结算（投诉期间的任务 tick 会走到这里）
    if order.status == states.ORDER_AFTERSALE or (order.settlement_status or "").startswith(
        "PAUSED"
    ):
        order.settlement_status = order.settlement_status or "SETTLEMENT_BLOCKED"
        return None
    if order.payment_status != PAYMENT_PAID or not order.guide_id:
        order.settlement_status = "SETTLEMENT_BLOCKED"
        return None
    rule = active_commission(db)
    if rule is None:
        # 抽成比例未配置：暂停结算，等运营配置后重算
        order.settlement_status = "SETTLEMENT_BLOCKED"
        return None
    gross = order.amount_cents + order.upgrade_amount_cents
    commission = gross * rule.rate_bp // 10000
    settlement = ProviderSettlement(
        id=new_id("settle"),
        order_id=order.id,
        provider_id=order.guide_id,
        gross_cents=gross,
        commission_cents=commission,
        net_cents=gross - commission,
        commission_rule_id=rule.id,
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


def list_settlements(db: Session, provider_id: str) -> list[ProviderSettlement]:
    return list(
        db.scalars(
            select(ProviderSettlement)
            .where(ProviderSettlement.provider_id == provider_id)
            .order_by(ProviderSettlement.created_at.desc())
        ).all()
    )
