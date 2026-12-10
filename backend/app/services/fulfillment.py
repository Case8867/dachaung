"""履约：到院打卡（GPS/人工补录）、取药凭证（手册 §9.3–9.4、§5.5）。

节点本身仍写 `order_events`，但到院打卡与取药凭证走独立入口，
以便把"GPS 成功"与"人工补录"分开统计，且凭证图片与订单绑定。
"""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import states
from app.core.responses import ApiError
from app.core.security import new_id, utcnow
from app.core.storage import StorageError, get_storage
from app.core.timeutil import parse_local_datetime
from app.models import Order, OrderPickupLog, User
from app.services.orders import add_order_event, add_order_event_record
from app.services.provider import optional_approved_guide


def _require_order(db: Session, order_id: str) -> Order:
    order = db.get(Order, order_id)
    if order is None:
        raise ApiError(404, "订单不存在")
    return order


def _assigned_guide(db: Session, viewer: User, order: Order):
    guide = optional_approved_guide(db, viewer)
    if not guide or guide.id != order.guide_id:
        raise ApiError(403, "仅接单陪诊师可执行该操作")
    return guide


def checkin(
    db: Session,
    viewer: User,
    order_id: str,
    latitude: float | None,
    longitude: float | None,
    accuracy: float | None,
) -> Order:
    """到院打卡：必须带 GPS 坐标；定位失败请走人工补录。"""
    order = _require_order(db, order_id)
    _assigned_guide(db, viewer, order)
    if order.status != states.ORDER_WAIT_SERVICE:
        raise ApiError(409, "当前状态不可打卡到院")
    if latitude is None or longitude is None:
        raise ApiError(422, "缺少定位坐标；定位失败请使用人工补录并填写原因")
    return add_order_event_record(
        db,
        viewer,
        order_id,
        "到达医院",
        {"latitude": latitude, "longitude": longitude, "accuracy": accuracy, "manual": False},
    )


def manual_checkin(db: Session, viewer: User, order_id: str, reason: str) -> Order:
    order = _require_order(db, order_id)
    _assigned_guide(db, viewer, order)
    if order.status != states.ORDER_WAIT_SERVICE:
        raise ApiError(409, "当前状态不可补录到院")
    text = (reason or "").strip()
    if not text:
        raise ApiError(422, "人工补录必须填写定位失败原因")
    return add_order_event_record(
        db, viewer, order_id, "到达医院", {"manual": True, "abnormalReason": text[:200]}
    )


def submit_pickup(
    db: Session,
    viewer: User,
    order_id: str,
    pickup_at: str,
    data: bytes | None,
) -> dict:
    """上传取药凭证：需要订单级"代取药"授权，状态只表示"已提交记录"。"""
    from app.services.records import MAX_FILE_SIZE, _detect_image

    order = _require_order(db, order_id)
    _assigned_guide(db, viewer, order)
    if not order.medication_pickup_consent:
        raise ApiError(403, "患者未授权本次代取药")
    if order.status not in (states.ORDER_IN_SERVICE, states.ORDER_PENDING_CONFIRM):
        raise ApiError(409, "当前状态不可提交取药记录")
    parsed = parse_local_datetime(pickup_at)
    if parsed > utcnow() + timedelta(minutes=5):
        raise ApiError(422, "取药时间不能晚于当前时间")

    existing = db.scalar(select(OrderPickupLog).where(OrderPickupLog.order_id == order.id))
    if existing is not None:
        raise ApiError(409, "已提交过取药凭证")

    object_key = ""
    size = 0
    mime = ""
    if data:
        if len(data) > MAX_FILE_SIZE:
            raise ApiError(413, "凭证图片超出 10 MiB 限制")
        extension = _detect_image(data)
        object_key = f"pickup_{new_id('rec')}.{extension}"
        try:
            get_storage().put(
                object_key,
                data,
                "image/jpeg" if extension == "jpeg" else "image/png",
            )
        except StorageError as exc:
            raise ApiError(500, "取药凭证存储失败") from exc
        size = len(data)
        mime = "image/jpeg" if extension == "jpeg" else "image/png"

    log = OrderPickupLog(
        id=new_id("pickup"),
        order_id=order.id,
        provider_id=viewer.guide_id,
        pickup_at=parsed,
        receipt_object_key=object_key,
        receipt_content_type=mime,
        receipt_size=size,
        submitted_at=utcnow(),
    )
    db.add(log)
    add_order_event(
        db,
        order,
        "陪诊师已提交取药记录",
        viewer.name,
        event_type="pickup_submitted",
        actor_id=viewer.id,
        payload={"pickupAt": pickup_at, "hasReceipt": bool(object_key)},
    )
    db.commit()
    return serialize_pickup(db, viewer, log)


def serialize_pickup(db: Session, viewer: User, log: OrderPickupLog) -> dict:
    from app.services.downloads import issue_download

    url = (
        issue_download(db, viewer, "pickup", log.id, log.receipt_object_key)
        if log.receipt_object_key
        else None
    )
    return {
        "id": log.id,
        "orderId": log.order_id,
        "pickupAt": log.pickup_at.isoformat() + "Z",
        "submittedAt": log.submitted_at.isoformat() + "Z",
        "hasReceipt": bool(log.receipt_object_key),
        "receiptUrl": url,
    }


def list_pickups(db: Session, viewer: User, order: Order) -> list[dict]:
    rows = db.scalars(
        select(OrderPickupLog)
        .where(OrderPickupLog.order_id == order.id)
        .order_by(OrderPickupLog.created_at)
    ).all()
    return [serialize_pickup(db, viewer, row) for row in rows]
