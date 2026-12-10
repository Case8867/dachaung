"""履约与售后接口：到院打卡、取药凭证、投诉、重新匹配、套餐升级（手册 §9、§10、§5.4）。"""

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ApiError, ok
from app.core.serialize import serialize_order
from app.models import Order, User
from app.services import aftersale, fulfillment, late, upgrade
from app.services import orders as order_service

router = APIRouter(tags=["fulfillment"])


def _order(db: Session, order_id: str, user: User) -> Order:
    order, full = order_service.order_access(db, order_id, user)
    if not full:
        raise ApiError(403, "无权操作该订单")
    return order


@router.post("/orders/{order_id}/checkin")
def post_checkin(
    order_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    latitude = payload.get("latitude")
    longitude = payload.get("longitude")
    accuracy = payload.get("accuracy")
    order = fulfillment.checkin(db, user, order_id, latitude, longitude, accuracy)
    return ok(serialize_order(order, user, db))


@router.post("/orders/{order_id}/checkin/manual")
def post_manual_checkin(
    order_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = fulfillment.manual_checkin(db, user, order_id, str(payload.get("reason") or ""))
    return ok(serialize_order(order, user, db))


@router.post("/orders/{order_id}/medication-pickup-logs")
async def post_pickup_log(
    order_id: str,
    pickup_at: str = Form(..., alias="pickupAt"),
    receipt: UploadFile | None = File(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    data = await receipt.read() if receipt is not None else None
    result = fulfillment.submit_pickup(db, user, order_id, pickup_at, data)
    return ok(result)


@router.get("/orders/{order_id}/medication-pickup-logs")
def get_pickup_logs(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = _order(db, order_id, user)
    return ok(fulfillment.list_pickups(db, user, order))


@router.post("/orders/{order_id}/complaints")
def post_complaint(
    order_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    _order(db, order_id, user)
    return ok(aftersale.create_complaint(db, user, order_id, payload))


@router.get("/orders/{order_id}/complaints")
def get_complaints(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = _order(db, order_id, user)
    return ok(aftersale.list_complaints(db, order))


@router.post("/orders/{order_id}/rematch")
def post_rematch(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = late.rematch(db, user, order_id)
    return ok(serialize_order(order, user, db))


@router.get("/orders/{order_id}/upgrade")
def get_upgrade_quote(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = _order(db, order_id, user)
    return ok(upgrade.upgrade_quote(db, user, order))


@router.post("/orders/{order_id}/upgrade")
def post_upgrade_payment(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = _order(db, order_id, user)
    return ok(upgrade.create_upgrade_payment(db, user, order))
