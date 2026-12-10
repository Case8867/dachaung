"""指定陪诊师邀请（手册 §8.2）。"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ApiError, ok
from app.models import User
from app.services import matching
from app.services import orders as order_service

router = APIRouter(tags=["matching"])


@router.get("/provider-invitations")
def get_invitations(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict:
    return ok(matching.list_invitations(db, user))


@router.post("/orders/{order_id}/provider-invitations")
def post_invitation(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order, full = order_service.order_access(db, order_id, user)
    if not full or order.owner_id != user.id:
        raise ApiError(403, "仅下单人可发起指定邀请")
    if not order.guide_id:
        raise ApiError(422, "订单尚未指定陪诊师")
    invitation = matching.create_invitation(db, order, order.guide_id)
    return ok(matching.serialize_invitation(db, invitation))


@router.post("/provider-invitations/{invitation_id}/accept")
def post_accept(
    invitation_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = matching.accept_invitation(db, user, invitation_id)
    from app.core.serialize import serialize_order

    return ok(serialize_order(order, user, db))


@router.post("/provider-invitations/{invitation_id}/reject")
def post_reject(
    invitation_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = matching.reject_invitation(db, user, invitation_id)
    from app.core.serialize import serialize_order

    return ok(serialize_order(order, user, db) if order else {"rejected": True})
