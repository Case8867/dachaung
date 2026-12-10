"""陪诊师后台管理：审核、资质、培训、服务状态与违规记录（手册 §9.1、§16）。"""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.responses import ApiError
from app.core.security import new_id, utcnow
from app.core.timeutil import parse_local_date
from app.models import (
    Guide,
    GuideHospital,
    Hospital,
    Order,
    ProviderCredential,
    ProviderTrainingRecord,
    ProviderViolation,
    User,
)

REVIEW_STATUSES = ("approved", "rejected", "pending")
SERVICE_STATUSES = ("available", "paused")


def serialize_provider(db: Session, row: Guide, user: User | None) -> dict:
    orders = db.scalar(
        select(func.count(Order.id)).where(Order.guide_id == row.id)
    ) or 0
    completed = db.scalar(
        select(func.count(Order.id)).where(Order.guide_id == row.id, Order.status == "COMPLETED")
    ) or 0
    return {
        "id": row.id,
        "userId": row.user_id,
        "name": row.name,
        "phone": user.masked_phone if user else "",
        "city": row.city,
        "area": row.area,
        "experience": row.experience,
        "reviewStatus": row.review_status,
        "serviceStatus": row.service_status,
        "hospitalIds": row.hospital_ids or [],
        "services": row.services or [],
        "orderCount": orders,
        "completedCount": completed,
        "createdAt": row.created_at.isoformat() + "Z",
    }


def list_providers(
    db: Session, status: str = "", keyword: str = "", limit: int = 100
) -> list[dict]:
    stmt = select(Guide).order_by(Guide.created_at.desc()).limit(max(1, min(limit, 300)))
    if status:
        if status not in REVIEW_STATUSES:
            raise ApiError(422, "审核状态无效")
        stmt = stmt.where(Guide.review_status == status)
    if keyword:
        like = f"%{keyword.strip()}%"
        stmt = stmt.where(or_(Guide.name.like(like), Guide.city.like(like)))
    rows = db.scalars(stmt).all()
    users = {
        user.id: user
        for user in db.scalars(
            select(User).where(User.id.in_([row.user_id for row in rows]))
        ).all()
    } if rows else {}
    return [serialize_provider(db, row, users.get(row.user_id)) for row in rows]


def get_provider(db: Session, guide_id: str) -> dict:
    row = db.get(Guide, guide_id)
    if row is None:
        raise ApiError(404, "陪诊师不存在")
    user = db.get(User, row.user_id)
    credentials = db.scalars(
        select(ProviderCredential)
        .where(ProviderCredential.provider_id == guide_id)
        .order_by(ProviderCredential.created_at.desc())
    ).all()
    trainings = db.scalars(
        select(ProviderTrainingRecord)
        .where(ProviderTrainingRecord.provider_id == guide_id)
        .order_by(ProviderTrainingRecord.created_at.desc())
    ).all()
    violations = db.scalars(
        select(ProviderViolation)
        .where(ProviderViolation.provider_id == guide_id)
        .order_by(ProviderViolation.created_at.desc())
    ).all()
    return {
        **serialize_provider(db, row, user),
        "credentials": [
            {
                "id": item.id,
                "credentialType": item.credential_type,
                "credentialNo": item.credential_no,
                "issuedAt": item.issued_at.isoformat() if item.issued_at else None,
                "expiresAt": item.expires_at.isoformat() if item.expires_at else None,
                "status": item.status,
                "reviewerId": item.reviewer_id,
                "reviewedAt": item.reviewed_at.isoformat() + "Z" if item.reviewed_at else None,
                "note": item.note,
            }
            for item in credentials
        ],
        "trainings": [
            {
                "id": item.id,
                "course": item.course,
                "examResult": item.exam_result,
                "completedAt": item.completed_at.isoformat() if item.completed_at else None,
                "validUntil": item.valid_until.isoformat() if item.valid_until else None,
            }
            for item in trainings
        ],
        "violations": [
            {
                "id": item.id,
                "orderId": item.order_id,
                "violationType": item.violation_type,
                "description": item.description,
                "penalty": item.penalty,
                "createdAt": item.created_at.isoformat() + "Z",
            }
            for item in violations
        ],
    }


def review_provider(db: Session, viewer: User, guide_id: str, payload: dict) -> dict:
    row = db.get(Guide, guide_id)
    if row is None:
        raise ApiError(404, "陪诊师不存在")
    status = str(payload.get("reviewStatus") or "").lower()
    if status not in REVIEW_STATUSES:
        raise ApiError(422, "审核状态无效")
    if status == "approved":
        city = str(payload.get("city") or row.city or "").strip()
        hospital_ids = payload.get("hospitalIds") or row.hospital_ids or []
        if not city or not hospital_ids:
            raise ApiError(422, "通过审核前必须设置服务城市与可服务医院")
        missing = [
            hid
            for hid in hospital_ids
            if db.get(Hospital, hid) is None
        ]
        if missing:
            raise ApiError(422, "可服务医院不存在：" + "、".join(missing))
        row.city = city[:60]
        row.hospital_ids = list(dict.fromkeys(hospital_ids))
        existing = {
            item.hospital_id
            for item in db.scalars(
                select(GuideHospital).where(GuideHospital.guide_id == row.id)
            ).all()
        }
        for hospital_id in row.hospital_ids:
            if hospital_id not in existing:
                db.add(GuideHospital(guide_id=row.id, hospital_id=hospital_id))
        row.service_status = "available"
    else:
        row.service_status = "paused"
    row.review_status = status
    row.updated_at = utcnow()
    user = db.get(User, row.user_id)
    if user is not None:
        user.review_status = status
    db.commit()
    return serialize_provider(db, row, user)


def update_provider(db: Session, viewer: User, guide_id: str, payload: dict) -> dict:
    row = db.get(Guide, guide_id)
    if row is None:
        raise ApiError(404, "陪诊师不存在")
    for key, attr, limit in (
        ("name", "name", 64),
        ("city", "city", 60),
        ("area", "area", 128),
        ("experience", "experience", 255),
    ):
        if key in payload:
            setattr(row, attr, str(payload[key] or "")[:limit])
    if "services" in payload:
        row.services = payload["services"] or []
    if "hospitalIds" in payload:
        hospital_ids = list(dict.fromkeys(payload["hospitalIds"] or []))
        missing = [hid for hid in hospital_ids if db.get(Hospital, hid) is None]
        if missing:
            raise ApiError(422, "可服务医院不存在：" + "、".join(missing))
        row.hospital_ids = hospital_ids
        for item in db.scalars(
            select(GuideHospital).where(GuideHospital.guide_id == row.id)
        ).all():
            db.delete(item)
        db.flush()
        for hospital_id in hospital_ids:
            db.add(GuideHospital(guide_id=row.id, hospital_id=hospital_id))
    if "serviceStatus" in payload:
        status = str(payload["serviceStatus"])
        if status not in SERVICE_STATUSES:
            raise ApiError(422, "接单状态无效")
        row.service_status = status
    row.updated_at = utcnow()
    db.commit()
    return serialize_provider(db, row, db.get(User, row.user_id))


def add_credential(db: Session, viewer: User, guide_id: str, payload: dict) -> dict:
    row = db.get(Guide, guide_id)
    if row is None:
        raise ApiError(404, "陪诊师不存在")
    credential_type = str(payload.get("credentialType") or "").strip()
    if not credential_type:
        raise ApiError(422, "资质类型必填")
    credential = ProviderCredential(
        id=new_id("cred"),
        provider_id=guide_id,
        credential_type=credential_type[:32],
        credential_no=str(payload.get("credentialNo") or "")[:64],
        object_key=str(payload.get("objectKey") or "")[:255],
        issued_at=parse_local_date(payload["issuedAt"]) if payload.get("issuedAt") else None,
        expires_at=parse_local_date(payload["expiresAt"]) if payload.get("expiresAt") else None,
        note=str(payload.get("note") or "")[:200],
    )
    db.add(credential)
    db.commit()
    return {"id": credential.id, "status": credential.status}


def review_credential(db: Session, viewer: User, credential_id: str, payload: dict) -> dict:
    row = db.get(ProviderCredential, credential_id)
    if row is None:
        raise ApiError(404, "资质记录不存在")
    status = str(payload.get("status") or "").upper()
    if status not in ("APPROVED", "REJECTED", "PENDING"):
        raise ApiError(422, "资质状态无效")
    row.status = status
    row.reviewer_id = viewer.id
    row.reviewed_at = utcnow()
    row.note = str(payload.get("note") or row.note)[:200]
    db.commit()
    return {"id": row.id, "status": row.status}


def add_training(db: Session, viewer: User, guide_id: str, payload: dict) -> dict:
    row = db.get(Guide, guide_id)
    if row is None:
        raise ApiError(404, "陪诊师不存在")
    course = str(payload.get("course") or "").strip()
    if not course:
        raise ApiError(422, "培训课程必填")
    record = ProviderTrainingRecord(
        id=new_id("train"),
        provider_id=guide_id,
        course=course[:120],
        exam_result=str(payload.get("examResult") or "")[:32],
        completed_at=parse_local_date(payload["completedAt"])
        if payload.get("completedAt")
        else None,
        valid_until=parse_local_date(payload["validUntil"]) if payload.get("validUntil") else None,
    )
    db.add(record)
    db.commit()
    return {"id": record.id}


def add_violation(db: Session, viewer: User, guide_id: str, payload: dict) -> dict:
    row = db.get(Guide, guide_id)
    if row is None:
        raise ApiError(404, "陪诊师不存在")
    violation_type = str(payload.get("violationType") or "").strip()
    description = str(payload.get("description") or "").strip()
    if not violation_type or len(description) < 5:
        raise ApiError(422, "违规类型必填，说明至少 5 个字")
    violation = ProviderViolation(
        id=new_id("viol"),
        provider_id=guide_id,
        order_id=str(payload.get("orderId") or "")[:48],
        violation_type=violation_type[:32],
        description=description[:500],
        penalty=str(payload.get("penalty") or "")[:200],
        recorded_by=viewer.id,
    )
    db.add(violation)
    db.commit()
    return {"id": violation.id}


def list_violations(db: Session, guide_id: str) -> list[dict]:
    rows = db.scalars(
        select(ProviderViolation)
        .where(ProviderViolation.provider_id == guide_id)
        .order_by(ProviderViolation.created_at.desc())
    ).all()
    return [
        {
            "id": row.id,
            "orderId": row.order_id,
            "violationType": row.violation_type,
            "description": row.description,
            "penalty": row.penalty,
            "createdAt": row.created_at.isoformat() + "Z",
        }
        for row in rows
    ]
