"""医院 / 院区 / 科室 / 挂号渠道 / 陪诊师目录查询（运行时读数据库）。

历史实现直接读 `data/directory.json`，导致 `models.Hospital/Guide` 成为
无人读写的"死模型"，审核脚本改了库也不生效。现在 JSON 只作导入源，
导入逻辑见 `app/services/catalog_seed.py`。
"""

import math

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.geo import GCJ02, format_distance, haversine_meters, valid_point
from app.models import (
    City,
    Doctor,
    Guide,
    Hospital,
    HospitalBookingChannel,
    HospitalBranch,
    HospitalDepartment,
)
from app.models.catalog import HOSPITAL_ACTIVE


def _distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def list_cities(db: Session) -> list[City]:
    return list(db.scalars(select(City).order_by(City.name)).all())


def _city(db: Session, name: str) -> City | None:
    return db.scalar(select(City).where(City.name == name))


def normalize_city(db: Session, raw: str) -> str:
    value = (raw or "").strip()
    if not value:
        return value
    for city in list_cities(db):
        if value == city.name or value in (city.aliases or []):
            return city.name
    if value.endswith("市"):
        return value
    return value + "市" if len(value) <= 4 else value


def reverse_city(db: Session, latitude: float, longitude: float) -> dict:
    settings = get_settings()
    if settings.tencent_map_key:
        try:
            with httpx.Client(timeout=5.0) as client:
                response = client.get(
                    "https://apis.map.qq.com/ws/geocoder/v1/",
                    params={
                        "location": f"{latitude},{longitude}",
                        "key": settings.tencent_map_key,
                    },
                )
                data = response.json()
                if data.get("status") == 0:
                    address = data["result"].get("address_component", {})
                    return {
                        "city": normalize_city(db, address.get("city", "")),
                        "district": address.get("district", ""),
                    }
        except Exception:
            pass

    best: City | None = None
    best_distance = float("inf")
    for city in list_cities(db):
        if not city.latitude and not city.longitude:
            continue
        distance = _distance_km(latitude, longitude, city.latitude, city.longitude)
        if distance < best_distance:
            best_distance = distance
            best = city
    if not best or best_distance > 200:
        return {"city": "", "district": ""}
    return {"city": best.name, "district": ""}


def _departments(db: Session, hospital_id: str) -> list[str]:
    rows = db.execute(
        select(HospitalDepartment.name)
        .join(HospitalBranch, HospitalDepartment.branch_id == HospitalBranch.id)
        .where(
            HospitalBranch.hospital_id == hospital_id,
            HospitalBranch.service_status == HOSPITAL_ACTIVE,
            HospitalDepartment.status == HOSPITAL_ACTIVE,
        )
        .order_by(HospitalDepartment.name)
    ).all()
    return list(dict.fromkeys(row[0] for row in rows))


def _branches(db: Session, hospital_id: str) -> list[HospitalBranch]:
    return list(
        db.scalars(
            select(HospitalBranch)
            .where(HospitalBranch.hospital_id == hospital_id)
            .order_by(HospitalBranch.name)
        ).all()
    )


def _origin_coordinates(db: Session, city: str) -> tuple[float, float] | None:
    """没有用户坐标时，退回城市中心作为排序基准。"""
    row = _city(db, city)
    if row and (row.latitude or row.longitude):
        return row.latitude, row.longitude
    return None


def _primary_branch(
    db: Session, hospital_id: str, latitude: float | None, longitude: float | None
) -> tuple[HospitalBranch | None, float | None]:
    """返回（最近院区, 距离公里）。优先用院区坐标，缺失时退回城市中心。"""
    branches = [
        branch
        for branch in _branches(db, hospital_id)
        if branch.service_status == HOSPITAL_ACTIVE
    ]
    if not branches:
        return None, None
    if latitude is None or longitude is None:
        return branches[0], None

    best = branches[0]
    best_distance: float | None = None
    for branch in branches:
        if branch.latitude is None or branch.longitude is None:
            continue
        distance = _distance_km(latitude, longitude, branch.latitude, branch.longitude)
        if best_distance is None or distance < best_distance:
            best, best_distance = branch, distance
    if best_distance is not None:
        return best, best_distance

    fallback = _origin_coordinates(db, best.city)
    if fallback is None:
        return best, None
    return best, _distance_km(latitude, longitude, fallback[0], fallback[1])


def serialize_hospital(
    db: Session,
    hospital: Hospital,
    latitude: float | None = None,
    longitude: float | None = None,
) -> dict:
    branch, distance = _primary_branch(db, hospital.id, latitude, longitude)
    data = {
        "id": hospital.id,
        "name": hospital.name,
        "city": hospital.city,
        "address": branch.address if branch and branch.address else hospital.address,
        "notice": hospital.notice,
        "verified": hospital.status == HOSPITAL_ACTIVE,
        "departments": _departments(db, hospital.id),
        "branchId": branch.id if branch else "",
        "branchName": branch.name if branch else "",
        "status": hospital.status,
    }
    if distance is not None:
        data["distanceText"] = f"{distance:.1f}公里"
    return data


def list_hospital_branches(
    db: Session,
    city: str,
    keyword: str = "",
    latitude: float | None = None,
    longitude: float | None = None,
    limit: int = 100,
) -> list[dict]:
    """按具体院区返回可预约目录；距离仅使用已核验 GCJ-02 坐标计算。"""
    canonical = normalize_city(db, city)
    stmt = (
        select(HospitalBranch, Hospital)
        .join(Hospital, Hospital.id == HospitalBranch.hospital_id)
        .where(
            Hospital.city == canonical,
            Hospital.status == HOSPITAL_ACTIVE,
            HospitalBranch.service_status == HOSPITAL_ACTIVE,
        )
        .order_by(Hospital.name, HospitalBranch.name)
    )
    rows = db.execute(stmt).all()
    query = (keyword or "").strip().casefold()
    origin_valid = valid_point(latitude, longitude)
    items: list[dict] = []
    for branch, hospital in rows:
        address = branch.address or hospital.address
        searchable = " ".join(
            (hospital.name, branch.name, address, branch.district, branch.city or hospital.city)
        ).casefold()
        if query and query not in searchable:
            continue
        verified = (
            branch.coordinate_system == GCJ02
            and branch.coordinate_verified is True
            and valid_point(branch.latitude, branch.longitude)
        )
        item = {
            "hospitalId": hospital.id,
            "branchId": branch.id,
            "hospitalName": hospital.name,
            "name": hospital.name,
            "branchName": branch.name,
            "city": branch.city or hospital.city,
            "district": branch.district or "",
            "address": address,
            "hasVerifiedCoordinates": bool(verified),
        }
        if verified:
            item["latitude"] = branch.latitude
            item["longitude"] = branch.longitude
            item["coordinateSystem"] = GCJ02
            if origin_valid:
                meters = haversine_meters(
                    latitude, longitude, branch.latitude, branch.longitude
                )
                item["distanceMeters"] = int(round(meters))
                item["distanceText"] = format_distance(meters)
                item["distanceType"] = "straight_line"
        items.append(item)

    if origin_valid:
        items.sort(
            key=lambda item: (
                item.get("distanceMeters") is None,
                item.get("distanceMeters", float("inf")),
                item["hospitalName"],
                item["branchName"],
            )
        )
    else:
        items.sort(key=lambda item: (item["hospitalName"], item["branchName"]))
    return items[: max(1, min(int(limit or 100), 200))]


def list_hospitals(
    db: Session,
    city: str,
    latitude: float | None = None,
    longitude: float | None = None,
) -> list[dict]:
    canonical = normalize_city(db, city)
    hospitals = db.scalars(
        select(Hospital)
        .where(Hospital.city == canonical, Hospital.status == HOSPITAL_ACTIVE)
        .order_by(Hospital.name)
    ).all()
    return [serialize_hospital(db, item, latitude, longitude) for item in hospitals]


def recommend_hospitals(
    db: Session,
    department: str,
    city: str = "",
    latitude: float | None = None,
    longitude: float | None = None,
    limit: int = 3,
) -> list[dict]:
    """按科室可用 + 距出发地直线距离排序，返回首屏候选（手册 §6.4）。"""
    stmt = select(Hospital).where(Hospital.status == HOSPITAL_ACTIVE)
    if city:
        stmt = stmt.where(Hospital.city == normalize_city(db, city))
    rows = [serialize_hospital(db, item, latitude, longitude) for item in db.scalars(stmt).all()]
    if department:
        rows = [row for row in rows if department in row["departments"]]

    def _sort_key(row: dict):
        text = row.get("distanceText")
        if not text:
            return (1, 0.0)
        return (0, float(text.removesuffix("公里")))

    rows.sort(key=_sort_key)
    return rows[:limit]


def search_directory(db: Session, query: str) -> list[dict]:
    keyword = query.strip()
    if not keyword:
        return []
    results: list[dict] = []
    for city in list_cities(db):
        names = [city.name, *(city.aliases or [])]
        if any(keyword in name for name in names):
            results.append(
                {
                    "id": f"city:{city.name}",
                    "type": "city",
                    "city": city.name,
                    "label": city.name,
                    "address": "按城市查看医院和陪诊师",
                }
            )
    for hospital in db.scalars(select(Hospital).where(Hospital.status == HOSPITAL_ACTIVE)).all():
        if keyword in hospital.name or keyword in hospital.address:
            item = serialize_hospital(db, hospital)
            item["type"] = "hospital"
            item["label"] = hospital.name
            results.append(item)
    return results[:20]


def list_doctors(db: Session, hospital_id: str, department: str | None = None) -> list[dict]:
    stmt = select(Doctor).where(Doctor.hospital_id == hospital_id)
    if department:
        stmt = stmt.where(Doctor.department == department)
    return [
        {
            "id": doctor.id,
            "hospitalId": doctor.hospital_id,
            "name": doctor.name,
            "title": doctor.title,
            "department": doctor.department,
        }
        for doctor in db.scalars(stmt.order_by(Doctor.name)).all()
    ]


def list_guides(db: Session, city: str, hospital_id: str | None = None) -> list[dict]:
    canonical = normalize_city(db, city)
    rows = db.scalars(
        select(Guide)
        .where(
            Guide.review_status == "approved",
            Guide.service_status == "available",
            Guide.city == canonical,
        )
        .order_by(Guide.name)
    ).all()
    result = []
    for guide in rows:
        if hospital_id and hospital_id not in (guide.hospital_ids or []):
            continue
        result.append(serialize_guide(guide))
    return result


def serialize_guide(guide: Guide) -> dict:
    return {
        "id": guide.id,
        "name": guide.name,
        "city": guide.city,
        "area": guide.area,
        "experience": guide.experience,
        "hospitalIds": guide.hospital_ids or [],
        "services": guide.services or [],
        "reviewStatus": guide.review_status,
        "serviceStatus": guide.service_status,
    }


def get_hospital(db: Session, hospital_id: str) -> dict | None:
    if not hospital_id:
        return None
    hospital = db.get(Hospital, hospital_id)
    return serialize_hospital(db, hospital) if hospital else None


def list_branches(db: Session, hospital_id: str) -> list[dict]:
    return [
        {
            "id": row.id,
            "name": row.name,
            "address": row.address,
            "district": row.district,
            "latitude": row.latitude,
            "longitude": row.longitude,
            "serviceStatus": row.service_status,
        }
        for row in _branches(db, hospital_id)
    ]


def list_departments(db: Session, branch_id: str) -> list[dict]:
    rows = db.scalars(
        select(HospitalDepartment)
        .join(HospitalBranch, HospitalDepartment.branch_id == HospitalBranch.id)
        .where(
            HospitalDepartment.branch_id == branch_id,
            HospitalDepartment.status == HOSPITAL_ACTIVE,
            HospitalBranch.service_status == HOSPITAL_ACTIVE,
        )
        .order_by(HospitalDepartment.name)
    ).all()
    return [{"id": row.id, "name": row.name} for row in rows]


def get_branch(db: Session, branch_id: str) -> dict | None:
    if not branch_id:
        return None
    branch = db.get(HospitalBranch, branch_id)
    if not branch:
        return None
    hospital = db.get(Hospital, branch.hospital_id)
    return {
        "id": branch.id,
        "hospitalId": branch.hospital_id,
        "hospitalName": hospital.name if hospital else "",
        "name": branch.name,
        "address": branch.address,
        "city": branch.city,
        "district": branch.district,
        "latitude": branch.latitude,
        "longitude": branch.longitude,
        "serviceStatus": branch.service_status,
    }


def booking_channels(db: Session, branch_id: str) -> list[dict]:
    rows = db.scalars(
        select(HospitalBookingChannel).where(HospitalBookingChannel.branch_id == branch_id)
    ).all()
    return [
        {
            "id": row.id,
            "type": row.channel_type,
            "officialUrl": row.official_url,
            "instructions": row.instructions,
            "verifiedBy": row.verified_by,
            "verifiedAt": row.verified_at.isoformat() + "Z" if row.verified_at else None,
        }
        for row in rows
    ]


def get_doctor(db: Session, doctor_id: str) -> dict | None:
    if not doctor_id:
        return None
    doctor = db.get(Doctor, doctor_id)
    if not doctor:
        return None
    return {
        "id": doctor.id,
        "hospitalId": doctor.hospital_id,
        "name": doctor.name,
        "title": doctor.title,
        "department": doctor.department,
    }


def get_guide(db: Session, guide_id: str) -> dict | None:
    if not guide_id:
        return None
    guide = db.get(Guide, guide_id)
    return serialize_guide(guide) if guide else None


def guide_user_id(db: Session, guide_id: str) -> str | None:
    guide = db.get(Guide, guide_id) if guide_id else None
    return guide.user_id if guide else None
