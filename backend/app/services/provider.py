"""陪诊师（provider）账号与资料。"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import states
from app.core.responses import ApiError
from app.models import Guide, Order, User
from app.services.directory import serialize_guide

EDITABLE_FIELDS = ("name", "area", "experience", "services")


def optional_approved_guide(db: Session, viewer: User) -> Guide | None:
    """当前账号对应的已审核陪诊师档案；不是陪诊师或未审核时返回 None。"""
    if viewer.role != "guide" or not viewer.guide_id:
        return None
    guide = db.get(Guide, viewer.guide_id)
    if not guide or guide.review_status != "approved":
        return None
    return guide


def require_approved_guide(db: Session, viewer: User) -> Guide:
    guide = optional_approved_guide(db, viewer)
    if guide is None:
        raise ApiError(403, "陪诊师资料未审核或不存在")
    return guide


def provider_busy(db: Session, guide_id: str) -> bool:
    """是否仍有占用中的订单（PROVIDER_BUSY_STATES）。"""
    count = db.scalar(
        select(func.count(Order.id)).where(
            Order.guide_id == guide_id,
            Order.status.in_(states.PROVIDER_BUSY_STATES),
        )
    )
    return bool(count)


def require_accept_eligible(db: Session, guide: Guide) -> None:
    """接单资格：审核通过 + 服务状态可接单 + 无进行中订单（暂不支持并行）。"""
    if guide.review_status != "approved":
        raise ApiError(403, "陪诊师资料未审核通过，不能接单")
    if (guide.service_status or "available") != "available":
        raise ApiError(403, "陪诊师当前已暂停接单")
    if provider_busy(db, guide.id):
        raise ApiError(409, "已有进行中的订单，暂不能接新单")


def guide_payload(db: Session, viewer: User) -> dict:
    return serialize_guide(require_approved_guide(db, viewer))


def update_profile(db: Session, viewer: User, payload: dict) -> dict:
    guide = require_approved_guide(db, viewer)
    for key in EDITABLE_FIELDS:
        if key in payload:
            setattr(guide, key, payload[key])
    # 资料变更后重新进入审核
    guide.review_status = "pending"
    viewer.review_status = "pending"
    db.commit()
    return serialize_guide(guide)
