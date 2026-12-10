"""套餐升级（手册 §5.4）。

规则：普通门诊 → 全程陪诊，原订单编号不变，先展示差价、用户确认并支付差价，
支付成功后才解锁新增服务范围。差价单独记入 `upgrade_amount_cents`，不覆盖原支付。
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import states
from app.core.responses import ApiError
from app.core.security import new_id, utcnow
from app.models import Order, OrderVersion, ServicePackage
from app.services import payments
from app.services.orders import add_order_event
from app.services.pricing import quote

UPGRADE_TARGET = "full"


def _current_package_code(db: Session, order: Order) -> str:
    package = db.get(ServicePackage, order.package_id) if order.package_id else None
    return package.code if package else ""


def upgrade_quote(db: Session, viewer, order: Order) -> dict:
    if order.owner_id != viewer.id:
        raise ApiError(403, "仅下单人可申请升级套餐")
    if order.status not in (
        states.ORDER_WAIT_SERVICE,
        states.ORDER_IN_SERVICE,
        states.ORDER_PENDING_CONFIRM,
    ):
        raise ApiError(409, "当前订单状态不可升级套餐")
    if _current_package_code(db, order) == UPGRADE_TARGET:
        raise ApiError(409, "当前已是全程陪诊")
    target = quote(db, UPGRADE_TARGET)
    diff = target["priceCents"] - order.amount_cents
    if diff <= 0:
        raise ApiError(409, "套餐差价未配置，暂不可升级")
    return {
        "orderId": order.id,
        "fromPackageId": order.package_id,
        "toPackageId": target["packageId"],
        "toPackageName": target["packageName"],
        "toVersionId": target["versionId"],
        "priceCents": target["priceCents"],
        "paidCents": order.amount_cents,
        "diffCents": diff,
        "content": target["content"],
    }


def create_upgrade_payment(db: Session, viewer, order: Order) -> dict:
    quote_data = upgrade_quote(db, viewer, order)
    payment, prepay = payments.create_payment(
        db, viewer, order, payments.pay.PAYMENT_UPGRADE, viewer.id, quote_data["diffCents"]
    )
    return payments.payment_payload(payment, prepay)


def apply_upgrade(db: Session, order: Order, diff_cents: int) -> None:
    """支付成功后落库：套餐版本升级 + 差价记录 + 变更快照。"""
    target = quote(db, UPGRADE_TARGET)
    before = {"packageId": order.package_id, "amountCents": order.amount_cents}
    order.package_id = target["packageId"]
    order.package_version_id = target["versionId"]
    order.upgrade_amount_cents = order.upgrade_amount_cents + diff_cents
    order.service_items = target["content"]
    order.updated_at = utcnow()
    after = {"packageId": order.package_id, "amountCents": order.amount_cents + order.upgrade_amount_cents}
    db.add(
        OrderVersion(
            id=new_id("over"),
            order_id=order.id,
            version=_next_version(db, order),
            before_json=before,
            after_json=after,
            change_type="upgrade",
            reason="用户确认升级全程陪诊并支付差价",
            operator_id=order.owner_id,
            user_confirmed_at=utcnow(),
        )
    )
    add_order_event(
        db,
        order,
        "套餐已升级为全程陪诊",
        "系统",
        event_type="package_upgraded",
        source="system",
        payload={"diffCents": diff_cents},
    )


def _next_version(db: Session, order: Order) -> int:
    last = db.scalar(
        select(OrderVersion)
        .where(OrderVersion.order_id == order.id)
        .order_by(OrderVersion.version.desc())
    )
    return (last.version + 1) if last else 1
