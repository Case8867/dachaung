"""订单主状态统一迁移入口（M7.2.5）。

所有订单状态写入都必须经过 `transition()`：
- 先用 `states.can_transition` 校验移民表是否允许；
- 再用 `WHERE id=? AND status=旧值` 的条件 UPDATE 原子推进，rowcount 非 1 即视为并发冲突；
- 冲突返回 409，绝不静默覆盖。
"""

from __future__ import annotations

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core import states
from app.core.responses import ApiError
from app.core.security import utcnow
from app.models import Order


def transition(
    db: Session,
    order: Order,
    target: str,
    *,
    values: dict | None = None,
    extra_conditions: tuple = (),
    allowed_from: tuple | None = None,
    actor_role: str = "",
    allowed_roles: tuple | None = None,
) -> Order:
    """原子地把订单主状态从当前值迁移到 target。

    Raises:
        ApiError(403): 触发角色不在允许集合内；
        ApiError(409): 当前状态不允许该目标、已处于目标状态、或并发冲突。
    """
    if allowed_roles is not None:
        if not actor_role or actor_role not in allowed_roles:
            raise ApiError(403, "当前角色无权执行该状态变更")

    current = order.status
    # 先把调用方在本次事务里已改的字段（如退款后的 payment_status）落库，
    # 避免下面的条件 UPDATE + refresh 读到旧值。
    db.flush()
    if allowed_from is not None and current not in allowed_from:
        raise ApiError(409, f"当前订单状态（{current}）不允许该操作")
    if current == target:
        raise ApiError(409, "订单已处于目标状态，请刷新后重试")
    if not states.can_transition(current, target):
        raise ApiError(409, f"订单状态不允许从 {current} 变更为 {target}")

    payload = {"status": target, "updated_at": utcnow()}
    if values:
        payload.update(values)
    stmt = (
        update(Order)
        .where(Order.id == order.id, Order.status == current, *extra_conditions)
        .values(**payload)
    )
    result = db.execute(stmt)
    if result.rowcount != 1:
        raise ApiError(409, "订单状态已变化，请刷新后重试")
    db.refresh(order)
    return order


def try_transition(
    db: Session,
    order: Order,
    target: str,
    *,
    values: dict | None = None,
    extra_conditions: tuple = (),
    allowed_from: tuple | None = None,
) -> bool:
    """供定时任务使用：并发/状态不符时返回 False 而不是抛错。"""
    try:
        transition(
            db,
            order,
            target,
            values=values,
            extra_conditions=extra_conditions,
            allowed_from=allowed_from,
        )
        return True
    except ApiError:
        return False
