from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ok
from app.core.serialize import guide_review_summary, serialize_order
from app.models import Order, User
from app.services import settlement
from app.services.provider import guide_payload, require_approved_guide, update_profile

router = APIRouter(tags=["guide"])


@router.get("/guide/profile")
def get_guide_profile(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict:
    return ok(guide_payload(db, user))


@router.patch("/guide/profile")
def patch_guide_profile(
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(update_profile(db, user, payload))


@router.post("/guide/profile/submit")
def submit_guide_profile(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict:
    require_approved_guide(db, user)
    return ok({"status": "pending"})


@router.get("/guide/income")
def get_guide_income(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict:
    guide = require_approved_guide(db, user)
    rows = settlement.list_settlements(db, guide.id)
    gross = sum(row.gross_cents for row in rows)
    commission = sum(row.commission_cents for row in rows)
    net = sum(row.net_cents for row in rows)
    pending = sum(row.net_cents for row in rows if row.status == "INITIATED")
    settled = net - pending
    items = [
        {
            "id": row.order_id,
            "title": "订单结算",
            "amountCents": row.net_cents,
            "commissionCents": row.commission_cents,
            "date": row.initiated_at.strftime("%Y-%m-%d"),
            "status": row.status,
        }
        for row in rows
    ]
    return ok(
        {
            "total": net,
            "gross": gross,
            "commission": commission,
            "pending": pending,
            "settled": settled,
            "items": items,
        }
    )


@router.get("/guide/orders")
def get_guide_orders(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict:
    guide = require_approved_guide(db, user)
    orders = db.scalars(
        select(Order)
        .where(Order.guide_id == guide.id)
        .order_by(Order.created_at.desc())
    ).all()
    return ok([serialize_order(order, user, db) for order in orders])


@router.get("/guide/reviews")
def get_guide_reviews(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict:
    guide = require_approved_guide(db, user)
    return ok(guide_review_summary(guide.id, db))
