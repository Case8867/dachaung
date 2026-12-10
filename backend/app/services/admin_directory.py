"""医院目录后台维护（手册 §6、§16）。

公开展示仍然只看 `status=active`；后台可以维护核验人/核验时间、服务状态与挂号渠道。
写入前统一做参数校验，所有写操作由路由层写审计。
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.responses import ApiError
from app.core.security import new_id, utcnow
from app.core.timeutil import parse_local_date
from app.models import (
    City,
    Hospital,
    HospitalBookingChannel,
    HospitalBranch,
    HospitalDepartment,
)

HOSPITAL_STATUSES = ("active", "paused", "pending", "disabled")


def serialize_city(row: City) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "aliases": row.aliases or [],
        "latitude": row.latitude,
        "longitude": row.longitude,
        "districts": row.districts or [],
        "status": row.status,
    }


def serialize_hospital(db: Session, row: Hospital) -> dict:
    branches = db.scalars(
        select(HospitalBranch).where(HospitalBranch.hospital_id == row.id)
    ).all()
    return {
        "id": row.id,
        "name": row.name,
        "city": row.city,
        "address": row.address,
        "notice": row.notice,
        "status": row.status,
        "source": row.source,
        "lastVerifiedAt": row.last_verified_at.isoformat() + "Z"
        if row.last_verified_at
        else None,
        "branchCount": len(branches),
        "createdAt": row.created_at.isoformat() + "Z",
    }


def serialize_branch(db: Session, row: HospitalBranch) -> dict:
    departments = db.scalars(
        select(HospitalDepartment)
        .where(HospitalDepartment.branch_id == row.id)
        .order_by(HospitalDepartment.name)
    ).all()
    channels = db.scalars(
        select(HospitalBookingChannel).where(HospitalBookingChannel.branch_id == row.id)
    ).all()
    return {
        "id": row.id,
        "hospitalId": row.hospital_id,
        "name": row.name,
        "address": row.address,
        "city": row.city,
        "district": row.district,
        "latitude": row.latitude,
        "longitude": row.longitude,
        "serviceStatus": row.service_status,
        "lastVerifiedAt": row.last_verified_at.isoformat() + "Z"
        if row.last_verified_at
        else None,
        "departments": [{"id": item.id, "name": item.name} for item in departments],
        "channels": [
            {
                "id": item.id,
                "type": item.channel_type,
                "officialUrl": item.official_url,
                "instructions": item.instructions,
                "verifiedBy": item.verified_by,
                "verifiedAt": item.verified_at.isoformat() + "Z" if item.verified_at else None,
            }
            for item in channels
        ],
    }


# ---- 城市 ----


def list_all_cities(db: Session) -> list[dict]:
    rows = db.scalars(select(City).order_by(City.name)).all()
    return [serialize_city(row) for row in rows]


def create_city(db: Session, payload: dict) -> dict:
    name = str(payload.get("name") or "").strip()
    if not name or len(name) > 60:
        raise ApiError(422, "城市名称无效")
    if db.scalar(select(City).where(City.name == name)):
        raise ApiError(409, "城市已存在")
    row = City(
        id="city_" + name,
        name=name,
        aliases=payload.get("aliases") or [],
        latitude=float(payload.get("latitude") or 0),
        longitude=float(payload.get("longitude") or 0),
        districts=payload.get("districts") or [],
        status=str(payload.get("status") or "active"),
    )
    db.add(row)
    db.commit()
    return serialize_city(row)


def update_city(db: Session, city_id: str, payload: dict) -> dict:
    row = db.get(City, city_id)
    if row is None:
        raise ApiError(404, "城市不存在")
    if "name" in payload:
        name = str(payload["name"] or "").strip()
        if not name:
            raise ApiError(422, "城市名称无效")
        row.name = name
    for key, attr in (("aliases", "aliases"), ("districts", "districts")):
        if key in payload:
            setattr(row, attr, payload[key] or [])
    for key, attr in (("latitude", "latitude"), ("longitude", "longitude")):
        if key in payload:
            setattr(row, attr, float(payload[key] or 0))
    if "status" in payload:
        row.status = str(payload["status"])
    db.commit()
    return serialize_city(row)


# ---- 医院 ----


def list_all_hospitals(db: Session, city: str = "") -> list[dict]:
    stmt = select(Hospital).order_by(Hospital.name)
    if city:
        stmt = stmt.where(Hospital.city == city)
    return [serialize_hospital(db, row) for row in db.scalars(stmt).all()]


def get_hospital_detail(db: Session, hospital_id: str) -> dict:
    row = db.get(Hospital, hospital_id)
    if row is None:
        raise ApiError(404, "医院不存在")
    branches = db.scalars(
        select(HospitalBranch).where(HospitalBranch.hospital_id == row.id)
    ).all()
    return {**serialize_hospital(db, row), "branches": [serialize_branch(db, item) for item in branches]}


def create_hospital(db: Session, viewer, payload: dict) -> dict:
    name = str(payload.get("name") or "").strip()
    city = str(payload.get("city") or "").strip()
    if not name or not city:
        raise ApiError(422, "医院名称与城市必填")
    if db.scalar(select(Hospital).where(Hospital.name == name, Hospital.city == city)):
        raise ApiError(409, "同名医院已存在")
    status = str(payload.get("status") or "pending")
    if status not in HOSPITAL_STATUSES:
        raise ApiError(422, "医院状态无效")
    row = Hospital(
        id=str(payload.get("id") or new_id("hospital")),
        name=name[:128],
        city=city[:60],
        address=str(payload.get("address") or "")[:255],
        notice=str(payload.get("notice") or "")[:255],
        status=status,
        source=str(payload.get("source") or "admin")[:120],
        last_verified_at=utcnow() if payload.get("verified") else None,
    )
    db.add(row)
    db.commit()
    return serialize_hospital(db, row)


def update_hospital(db: Session, viewer, hospital_id: str, payload: dict) -> dict:
    row = db.get(Hospital, hospital_id)
    if row is None:
        raise ApiError(404, "医院不存在")
    if "name" in payload:
        name = str(payload["name"] or "").strip()
        if not name:
            raise ApiError(422, "医院名称无效")
        row.name = name[:128]
    if "city" in payload:
        row.city = str(payload["city"] or "").strip()[:60]
    if "address" in payload:
        row.address = str(payload["address"] or "")[:255]
    if "notice" in payload:
        row.notice = str(payload["notice"] or "")[:255]
    if "status" in payload:
        status = str(payload["status"])
        if status not in HOSPITAL_STATUSES:
            raise ApiError(422, "医院状态无效")
        row.status = status
    if payload.get("verified"):
        row.last_verified_at = utcnow()
        row.source = str(payload.get("source") or row.source or "admin")[:120]
    db.commit()
    return serialize_hospital(db, row)


# ---- 院区 ----


def create_branch(db: Session, hospital_id: str, payload: dict) -> dict:
    hospital = db.get(Hospital, hospital_id)
    if hospital is None:
        raise ApiError(404, "医院不存在")
    name = str(payload.get("name") or "").strip() or "本部"
    if db.scalar(
        select(HospitalBranch).where(
            HospitalBranch.hospital_id == hospital_id, HospitalBranch.name == name
        )
    ):
        raise ApiError(409, "该院区已存在")
    row = HospitalBranch(
        id=str(payload.get("id") or new_id("branch")),
        hospital_id=hospital_id,
        name=name[:64],
        address=str(payload.get("address") or "")[:255],
        city=str(payload.get("city") or hospital.city)[:60],
        district=str(payload.get("district") or "")[:60],
        latitude=payload.get("latitude"),
        longitude=payload.get("longitude"),
        service_status=str(payload.get("serviceStatus") or "active"),
        last_verified_at=utcnow() if payload.get("verified") else None,
    )
    db.add(row)
    db.commit()
    return serialize_branch(db, row)


def update_branch(db: Session, branch_id: str, payload: dict) -> dict:
    row = db.get(HospitalBranch, branch_id)
    if row is None:
        raise ApiError(404, "院区不存在")
    for key, attr, limit in (
        ("name", "name", 64),
        ("address", "address", 255),
        ("city", "city", 60),
        ("district", "district", 60),
    ):
        if key in payload:
            setattr(row, attr, str(payload[key] or "")[:limit])
    if "latitude" in payload:
        row.latitude = payload["latitude"]
    if "longitude" in payload:
        row.longitude = payload["longitude"]
    if "serviceStatus" in payload:
        row.service_status = str(payload["serviceStatus"])
    if payload.get("verified"):
        row.last_verified_at = utcnow()
    db.commit()
    return serialize_branch(db, row)


# ---- 科室 ----


def add_department(db: Session, branch_id: str, payload: dict) -> dict:
    branch = db.get(HospitalBranch, branch_id)
    if branch is None:
        raise ApiError(404, "院区不存在")
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ApiError(422, "科室名称必填")
    department_id = f"{branch_id}:{name}"
    if db.get(HospitalDepartment, department_id):
        raise ApiError(409, "该科室已存在")
    row = HospitalDepartment(
        id=department_id,
        branch_id=branch_id,
        name=name[:64],
        aliases=payload.get("aliases") or [],
        status=str(payload.get("status") or "active"),
    )
    db.add(row)
    db.commit()
    return {"id": row.id, "name": row.name, "status": row.status}


def delete_department(db: Session, department_id: str) -> dict:
    row = db.get(HospitalDepartment, department_id)
    if row is None:
        raise ApiError(404, "科室不存在")
    db.delete(row)
    db.commit()
    return {"ok": True}


# ---- 挂号渠道 ----


def add_channel(db: Session, branch_id: str, viewer, payload: dict) -> dict:
    branch = db.get(HospitalBranch, branch_id)
    if branch is None:
        raise ApiError(404, "院区不存在")
    channel_type = str(payload.get("type") or "").strip()
    if not channel_type:
        raise ApiError(422, "渠道类型必填")
    row = HospitalBookingChannel(
        id=new_id("channel"),
        branch_id=branch_id,
        channel_type=channel_type[:32],
        official_url=str(payload.get("officialUrl") or "")[:255],
        instructions=str(payload.get("instructions") or "")[:255],
        verified_by=viewer.id,
        verified_at=utcnow(),
    )
    db.add(row)
    db.commit()
    return {
        "id": row.id,
        "type": row.channel_type,
        "officialUrl": row.official_url,
        "instructions": row.instructions,
    }


def delete_channel(db: Session, channel_id: str) -> dict:
    row = db.get(HospitalBookingChannel, channel_id)
    if row is None:
        raise ApiError(404, "挂号渠道不存在")
    db.delete(row)
    db.commit()
    return {"ok": True}
