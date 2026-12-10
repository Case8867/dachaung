"""迟到兜底与重新匹配（手册 §9.5–9.6、§21.1）。

- 约定时间 +10 分钟：提醒陪诊师；
- +15 分钟：通知患者并生成迟到异常记录；
- +30 分钟：患者可以选择重新匹配或取消（取消按售后规则处理）。

重新匹配后订单保留编号与支付记录，15 分钟无人接单转人工客服。
"""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import states
from app.core.responses import ApiError
from app.core.security import new_id, utcnow
from app.models import Message, Order, User
from app.models.payment import ProviderAssignment
from app.services.aftersale import add_event
from app.services.order_state import transition, try_transition

STAGE_MINUTES = {1: 10, 2: 15, 3: 30}
REMATCH_WAIT_MINUTES = 15


def _notify(db: Session, user_id: str, title: str, content: str, target: str) -> None:
    if not user_id:
        return
    db.add(
        Message(
            id=new_id("msg"),
            recipient_id=user_id,
            title=title,
            content=content,
            target=target,
        )
    )


def late_notices(db: Session, now=None) -> int:
    moment = now or utcnow()
    rows = db.scalars(
        select(Order).where(
            Order.status.in_((states.ORDER_WAIT_SERVICE, states.ORDER_IN_SERVICE)),
            Order.expected_meet_time.is_not(None),
            Order.late_stage < 3,
        )
    ).all()
    marked = 0
    for order in rows:
        late_minutes = (moment - order.expected_meet_time).total_seconds() / 60
        stage = order.late_stage
        new_stage = stage
        if late_minutes >= 30:
            new_stage = 3
        elif late_minutes >= 15:
            new_stage = 2
        elif late_minutes >= 10:
            new_stage = 1
        if new_stage <= stage:
            continue
        order.late_stage = new_stage
        marked += 1
        if new_stage == 1:
            _notify(
                db,
                order.guide_id and _guide_user_id(db, order.guide_id) or "",
                "预约时间已到，请尽快出发",
                f"{order.hospital} {order.department} 的陪诊订单已到约定时间，请尽快到达并打卡。",
                f"/pages/service/index?id={order.id}",
            )
            add_event(
                db,
                order,
                "陪诊师迟到 10 分钟，已提醒尽快到达",
                "late_10",
                None,
                payload={"lateMinutes": round(late_minutes)},
            )
        elif new_stage == 2:
            _notify(
                db,
                order.owner_id,
                "陪诊师尚未到达",
                f"约定时间已过 15 分钟，平台已联系陪诊师。如有疑问可通过订单消息沟通。",
                f"/pages/detail/index?id={order.id}",
            )
            add_event(
                db,
                order,
                "陪诊师迟到 15 分钟，已通知患者",
                "late_15",
                None,
                payload={"lateMinutes": round(late_minutes)},
            )
        else:
            _notify(
                db,
                order.owner_id,
                "可选择重新匹配陪诊师",
                "陪诊师迟到已超过 30 分钟，你可以重新匹配或取消订单（按平台退款规则处理）。",
                f"/pages/detail/index?id={order.id}",
            )
            add_event(
                db,
                order,
                "陪诊师迟到 30 分钟，可选择重新匹配或取消",
                "late_30",
                None,
                payload={"lateMinutes": round(late_minutes)},
            )
    if marked:
        db.commit()
    return marked


def _guide_user_id(db: Session, guide_id: str) -> str:
    from app.models import Guide

    guide = db.get(Guide, guide_id)
    return guide.user_id if guide else ""


def rematch(db: Session, viewer: User, order_id: str) -> Order:
    order = db.get(Order, order_id)
    if order is None:
        raise ApiError(404, "订单不存在")
    if order.owner_id != viewer.id:
        raise ApiError(403, "仅下单人可申请重新匹配")
    if order.status not in (states.ORDER_WAIT_SERVICE, states.ORDER_IN_SERVICE):
        raise ApiError(409, "当前订单状态不可重新匹配")
    if order.late_stage < 3:
        raise ApiError(409, "陪诊师迟到超过 30 分钟后才可选择重新匹配")
    if not order.guide_id:
        raise ApiError(409, "订单尚未分配陪诊师")

    previous = order.guide_id
    assignment = db.scalar(
        select(ProviderAssignment).where(
            ProviderAssignment.order_id == order.id,
            ProviderAssignment.provider_id == previous,
            ProviderAssignment.status == "active",
        )
    )
    if assignment is not None:
        assignment.status = "released"
        assignment.released_at = utcnow()
        assignment.change_reason = "用户因迟到申请重新匹配"
    transition(
        db,
        order,
        states.ORDER_WAIT_PROVIDER,
        allowed_from=(states.ORDER_WAIT_SERVICE, states.ORDER_IN_SERVICE),
        actor_role="user",
        values={
            "guide_id": "",
            "guide_name": "",
            "provider_pick_mode": "platform",
            "rematch_at": utcnow(),
            "late_stage": 0,
        },
    )
    add_event(
        db,
        order,
        "已重新匹配陪诊师，正在等待接单",
        "provider_rematched",
        viewer,
        payload={"previousProvider": previous},
    )
    db.commit()
    return order


def rematch_timeouts(db: Session, now=None) -> int:
    moment = now or utcnow()
    deadline = moment - timedelta(minutes=REMATCH_WAIT_MINUTES)
    rows = db.scalars(
        select(Order).where(
            Order.status == states.ORDER_WAIT_PROVIDER,
            Order.rematch_at.is_not(None),
            Order.rematch_at <= deadline,
            Order.cs_handoff_at.is_(None),
        )
    ).all()
    handled = 0
    for order in rows:
        if not try_transition(
            db,
            order,
            states.ORDER_AFTERSALE,
            allowed_from=(states.ORDER_WAIT_PROVIDER,),
            values={
                "cs_handoff_at": moment,
                "settlement_status": order.settlement_status or "REMATCH_CS_HANDOFF",
                "pre_aftersale_status": states.ORDER_WAIT_PROVIDER,
                "aftersale_source": "rematch_timeout",
            },
        ):
            continue
        handled += 1
        add_event(
            db,
            order,
            "重新匹配 15 分钟仍无人接单，已转人工客服",
            "rematch_cs_handoff",
            None,
        )
    if handled:
        db.commit()
    return handled


def release_assignment_on_cancel(db: Session, order: Order, reason: str) -> None:
    rows = db.scalars(
        select(ProviderAssignment).where(
            ProviderAssignment.order_id == order.id,
            ProviderAssignment.status == "active",
        )
    ).all()
    for row in rows:
        row.status = "released"
        row.released_at = utcnow()
        row.change_reason = reason
