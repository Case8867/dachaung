from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ApiError, ok
from app.core.serialize import serialize_order, serialize_public_order
from app.models import Order, User
from app.schemas.orders import (
    CancelRequest,
    ChangeHospitalRequest,
    CreateOrderRequest,
    EventRequest,
    RescheduleRequest,
    ReviewRequest,
)
from app.services.orders import (
    accept_order,
    add_order_event_record,
    add_review,
    cancel_order,
    change_hospital,
    confirm_completion,
    create_order,
    list_available,
    list_orders,
    order_access,
    reschedule,
)

router = APIRouter(tags=["orders"])


@router.get("/orders")
def get_orders(
    status: str = Query(default="", max_length=32),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    orders = list_orders(db, user, status)
    return ok([serialize_order(order, user, db) for order in orders])


@router.get("/orders/available")
def get_available_orders(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict:
    result = []
    for order, directed in list_available(db, user):
        result.append(
            serialize_order(order, user, db) if directed else serialize_public_order(order, db)
        )
    return ok(result)


@router.post("/orders")
def post_order(
    payload: CreateOrderRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = create_order(db, user, payload)
    return ok(serialize_order(order, user, db))


@router.get("/orders/{order_id}")
def get_order(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order, full = order_access(db, order_id, user)
    return ok(
        serialize_order(order, user, db) if full else serialize_public_order(order, db)
    )


@router.post("/orders/{order_id}/accept")
def post_accept(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = accept_order(db, user, order_id)
    return ok(serialize_order(order, user, db))


@router.put("/orders/{order_id}/reschedule")
def put_reschedule(
    order_id: str,
    payload: RescheduleRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = reschedule(db, user, order_id, payload.model_dump())
    return ok(serialize_order(order, user, db))


@router.put("/orders/{order_id}/change-hospital")
def put_change_hospital(
    order_id: str,
    payload: ChangeHospitalRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = change_hospital(db, user, order_id, payload.model_dump())
    return ok(serialize_order(order, user, db))


@router.post("/orders/{order_id}/cancel")
def post_cancel(
    order_id: str,
    payload: CancelRequest | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = cancel_order(db, user, order_id, payload.reason if payload else "用户取消")
    return ok(serialize_order(order, user, db))


@router.post("/orders/{order_id}/events")
def post_event(
    order_id: str,
    payload: EventRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    extra = {
        "latitude": payload.latitude,
        "longitude": payload.longitude,
        "accuracy": payload.accuracy,
        "manual": payload.manual,
        "abnormalReason": payload.abnormal_reason,
    }
    order = add_order_event_record(db, user, order_id, payload.title, extra)
    return ok(serialize_order(order, user, db))


@router.post("/orders/{order_id}/completion-confirm")
def post_completion_confirm(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = confirm_completion(db, user, order_id)
    return ok(serialize_order(order, user, db))


@router.post("/orders/{order_id}/review")
def post_review(
    order_id: str,
    payload: ReviewRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = add_review(db, user, order_id, payload.rating, payload.content)
    return ok(serialize_order(order, user, db))


@router.get("/orders/{order_id}/provider-replacement")
def get_provider_replacement(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """患者查看客服发起的更换陪诊师申请（需本人确认后才生效）。"""
    from app.services import admin as admin_service

    order, full = order_access(db, order_id, user)
    if not full or order.owner_id != user.id:
        raise ApiError(403, "仅下单人可查看更换申请")
    pending = [
        item
        for item in admin_service.list_replacements(db, order_id)
        if item["status"] == "PENDING_USER_CONFIRM"
    ]
    return ok(pending[0] if pending else None)


@router.post("/orders/{order_id}/provider-replacement/confirm")
def post_provider_replacement_confirm(
    order_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """患者确认或拒绝更换陪诊师：确认后才真正更换，订单编号保持不变。"""
    from app.services import admin as admin_service

    request_id = str(payload.get("requestId") or "").strip()
    if not request_id:
        raise ApiError(422, "缺少更换申请编号")
    accept = bool(payload.get("accept", True))
    result = admin_service.confirm_replacement(db, user, order_id, request_id, accept)
    order = db.get(Order, order_id)
    return ok({"replacement": result, "order": serialize_order(order, user, db)})
