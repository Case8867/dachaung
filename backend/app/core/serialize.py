from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import permissions, states
from app.core.security import beijing_string
from app.models import ChatMessage, Order, OrderEvent, Review, User
from app.models import payment as pay
from app.models import ServicePackage
from app.services.provider import optional_approved_guide


def _viewer_roles(db: Session, order: Order, viewer: User) -> tuple[bool, bool]:
    is_owner = viewer.id == order.owner_id
    guide = optional_approved_guide(db, viewer)
    is_assigned_guide = bool(guide and guide.id == order.guide_id)
    return is_owner, is_assigned_guide


def order_actions(db: Session, order: Order, viewer: User) -> dict:
    """服务端算好的可操作集合（手册 §3.2：前端隐藏按钮不构成权限控制）。"""
    is_owner, is_assigned_guide = _viewer_roles(db, order, viewer)
    status = order.status
    paid = order.payment_status == pay.PAYMENT_PAID
    can_pay = (
        is_owner
        or permissions.has_permission(db, viewer, order.patient_id, permissions.ORDER_PAY)
    ) and status == states.ORDER_WAIT_PAYMENT and not paid
    return {
        "canPay": can_pay,
        "canCancel": is_owner and status in (
            states.ORDER_WAIT_PROVIDER,
            states.ORDER_WAIT_PAYMENT,
            states.ORDER_WAIT_SERVICE,
            states.ORDER_IN_SERVICE,
        ),
        "canAccept": is_assigned_guide or (
            viewer.role == "guide"
            and status == states.ORDER_WAIT_PROVIDER
            and not order.guide_id
        ),
        "canService": is_assigned_guide
        and status in (states.ORDER_WAIT_SERVICE, states.ORDER_IN_SERVICE),
        "canSubmitCompletion": is_assigned_guide and status == states.ORDER_IN_SERVICE,
        "canConfirmCompletion": is_owner and status == states.ORDER_PENDING_CONFIRM,
        "canReview": is_owner and status == states.ORDER_COMPLETED,
        "canCall": (is_owner or is_assigned_guide)
        and status in (states.ORDER_WAIT_SERVICE, states.ORDER_IN_SERVICE),
        "canChat": (is_owner or is_assigned_guide)
        and status not in (states.ORDER_COMPLETED, states.ORDER_CANCELLED),
        "canRematch": is_owner
        and bool(order.guide_id)
        and order.late_stage >= 3
        and status in (states.ORDER_WAIT_SERVICE, states.ORDER_IN_SERVICE),
        "canUpgrade": is_owner and paid and order.package_id.endswith("normal")
        and status
        in (states.ORDER_WAIT_SERVICE, states.ORDER_IN_SERVICE, states.ORDER_PENDING_CONFIRM),
        "canComplain": is_owner
        and status
        in (
            states.ORDER_WAIT_SERVICE,
            states.ORDER_IN_SERVICE,
            states.ORDER_PENDING_CONFIRM,
            states.ORDER_COMPLETED,
        ),
        "canPickup": is_assigned_guide
        and bool(order.medication_pickup_consent)
        and status in (states.ORDER_IN_SERVICE, states.ORDER_PENDING_CONFIRM),
    }


def order_permissions(db: Session, order: Order, viewer: User) -> dict:
    """历史字段：见面地点与电话相关能力，保留给现有页面使用。"""
    is_owner, is_assigned_guide = _viewer_roles(db, order, viewer)
    status = order.status
    meeting = order.meeting or {}
    confirmed = set(meeting.get("confirmedBy") or [])
    role = "user" if is_owner else "guide" if is_assigned_guide else ""
    active = status in (states.ORDER_WAIT_SERVICE, states.ORDER_IN_SERVICE)
    return {
        "canCall": (is_owner or is_assigned_guide) and active,
        "canEditMeeting": (
            (is_owner and status in (states.ORDER_WAIT_PROVIDER, states.ORDER_WAIT_PAYMENT, states.ORDER_WAIT_SERVICE, states.ORDER_IN_SERVICE))
            or (is_assigned_guide and active)
        ),
        "canConfirmMeeting": active and bool(meeting) and bool(role) and role not in confirmed,
    }


def _iso(value) -> str | None:
    return value.isoformat() + "Z" if value else None


def serialize_order(order: Order, viewer: User, db: Session) -> dict:
    events = db.scalars(
        select(OrderEvent).where(OrderEvent.order_id == order.id).order_by(OrderEvent.at)
    ).all()
    review = db.scalar(select(Review).where(Review.order_id == order.id))
    package = db.get(ServicePackage, order.package_id) if order.package_id else None
    return {
        "id": order.id,
        "ownerId": order.owner_id,
        "patientId": order.patient_id,
        "patientName": order.patient_name,
        "hospitalId": order.hospital_id,
        "hospital": order.hospital,
        "hospitalBranchId": order.hospital_branch_id,
        "hospitalBranchName": order.hospital_branch_name,
        "city": order.city,
        "department": order.department,
        "doctorId": order.doctor_id,
        "doctorName": order.doctor_name,
        "guideId": order.guide_id,
        "guideName": order.guide_name,
        "customerName": order.customer_name,
        "meeting": order.meeting,
        "permissions": order_permissions(db, order, viewer),
        "actions": order_actions(db, order, viewer),
        "visitAt": beijing_string(order.visit_at),
        "createdAt": beijing_string(order.created_at, with_seconds=True),
        "hospitalLocation": (
            {
                "latitude": order.hospital_latitude,
                "longitude": order.hospital_longitude,
                "coordinateSystem": order.hospital_coordinate_system,
                "branchId": order.hospital_branch_id,
                "branchName": order.hospital_branch_name,
            }
            if order.hospital_latitude is not None
            and order.hospital_longitude is not None
            and order.hospital_coordinate_system == "GCJ02"
            else None
        ),
        "expectedMeetTime": beijing_string(order.expected_meet_time)
        if order.expected_meet_time
        else None,
        "departureAddress": order.departure_address,
        "patientNeeds": order.patient_needs,
        "packageId": order.package_id,
        "packageName": package.name if package else "",
        "packageVersionId": order.package_version_id,
        "amountCents": order.amount_cents,
        "amountText": f"{order.amount_cents / 100:.2f}",
        "upgradeAmountCents": order.upgrade_amount_cents,
        "paymentStatus": order.payment_status,
        "registrationStatus": order.registration_status,
        "settlementStatus": order.settlement_status,
        "providerPickMode": order.provider_pick_mode,
        "summaryShareConsent": order.summary_share_consent,
        "providerUploadConsent": order.provider_upload_consent,
        "medicationPickupConsent": order.medication_pickup_consent,
        "acceptAt": _iso(order.accept_at),
        "payDeadlineAt": _iso(order.pay_deadline_at),
        "paidAt": _iso(order.paid_at),
        "serviceStartedAt": _iso(order.service_started_at),
        "completedAt": _iso(order.completed_at),
        "lateStage": order.late_stage,
        "rematchAt": _iso(order.rematch_at),
        "csHandoffAt": _iso(order.cs_handoff_at),
        "cancelStage": order.cancel_stage,
        "refundCents": order.refund_cents,
        "budgetMin": order.budget_min,
        "budgetMax": order.budget_max,
        "serviceItems": order.service_items or [],
        "notes": order.notes,
        "status": order.status,
        "events": [
            {
                "title": event.title,
                "at": beijing_string(event.at),
                "by": event.by_name,
                "type": event.event_type,
                "source": event.source,
                "latitude": event.latitude,
                "longitude": event.longitude,
                "accuracy": event.accuracy,
                "abnormalReason": event.abnormal_reason,
            }
            for event in events
        ],
        "review": (
            {"rating": review.rating, "content": review.content}
            if review
            else None
        ),
    }


def serialize_public_order(order: Order, db: Session) -> dict:
    """抢单广场公共单：不暴露患者身份与联系方式。"""
    package = db.get(ServicePackage, order.package_id) if order.package_id else None
    return {
        "id": order.id,
        "hospitalId": order.hospital_id,
        "hospital": order.hospital,
        "hospitalBranchId": order.hospital_branch_id,
        "hospitalBranchName": order.hospital_branch_name,
        "city": order.city,
        "department": order.department,
        "visitAt": beijing_string(order.visit_at),
        "packageName": package.name if package else "",
        "amountCents": order.amount_cents,
        "serviceItems": order.service_items or [],
        "status": order.status,
        "events": [],
    }


def serialize_binding(binding, viewer_id: str, other_name: str = "") -> dict:
    outgoing = binding.requester_id == viewer_id
    return {
        "id": binding.id,
        "direction": "outgoing" if outgoing else "incoming",
        "userId": binding.target_id if outgoing else binding.requester_id,
        "name": other_name,
        "state": binding.state,
        "createdAt": beijing_string(binding.created_at, with_seconds=True),
        "updatedAt": beijing_string(binding.updated_at, with_seconds=True),
    }


def serialize_chat_message(message: ChatMessage, viewer_id: str) -> dict:
    return {
        "id": message.id,
        "content": message.content,
        "senderName": message.sender_name,
        "at": beijing_string(message.created_at, with_seconds=True),
        "mine": message.sender_id == viewer_id,
        "clientId": message.client_id,
    }


def serialize_conversation(order: Order, viewer: User) -> dict:
    title = order.guide_name if viewer.role == "user" else order.customer_name
    return {
        "id": order.id,
        "title": title or "订单会话",
        "subtitle": order.hospital,
        "status": order.status,
    }


def serialize_record(record, preview_url: str | None = None) -> dict:
    data = {
        "id": record.id,
        "patientId": record.patient_id,
        "title": record.title,
        "hospital": record.hospital,
        "patientName": record.patient_name,
        "recordDate": record.record_date.isoformat(),
    }
    if preview_url is not None:
        data["previewUrl"] = preview_url
    return data


def serialize_reminder(reminder) -> dict:
    return {
        "id": reminder.id,
        "title": reminder.title,
        "content": reminder.content,
        "remindAt": beijing_string(reminder.remind_at),
        "done": reminder.done,
    }


def guide_review_summary(guide_id: str, db: Session) -> dict:
    orders = db.scalars(select(Order.id).where(Order.guide_id == guide_id)).all()
    reviews = db.scalars(
        select(Review).where(Review.order_id.in_(orders)).order_by(Review.created_at.desc())
    ).all() if orders else []
    total = sum(review.rating for review in reviews)
    return {
        "rating": round(total / len(reviews), 1) if reviews else 0,
        "count": len(reviews),
        "items": [
            {
                "id": review.id,
                "rating": review.rating,
                "content": review.content,
                "createdAt": beijing_string(review.created_at, with_seconds=True),
            }
            for review in reviews
        ],
    }
