"""目录导入：把 `data/directory.json` 幂等写进数据库。

JSON 只是导入源，运行时读库。运营后续补院区、科室、挂号渠道时，
在 JSON 里加 `branches` 字段（结构见 `_branches_for`），再重跑
`scripts/seed_catalog.py` 即可，不需要改代码。
"""

import json
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    City,
    Doctor,
    Guide,
    GuideHospital,
    Hospital,
    HospitalBookingChannel,
    HospitalBranch,
    HospitalDepartment,
)
from app.models.catalog import CITY_ACTIVE, HOSPITAL_ACTIVE


def _utc(value) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        return parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def load_directory(path: Path | None = None) -> dict:
    target = path or get_settings().directory_path
    with target.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _branches_for(hospital: dict, city_center: dict | None) -> list[dict]:
    """JSON 没有院区信息时，按院址生成一个默认"本部"院区。"""
    branches = hospital.get("branches")
    if branches:
        return branches
    center = city_center or {}
    return [
        {
            "id": hospital["id"] + "_main",
            "name": hospital.get("branchName") or "本部",
            "address": hospital.get("address", ""),
            "city": hospital.get("city", ""),
            "district": hospital.get("district", ""),
            "latitude": hospital.get("latitude"),
            "longitude": hospital.get("longitude"),
            "departments": hospital.get("departments", []),
            "channels": hospital.get("bookingChannels", []),
            "_city_center": center,
        }
    ]


def _upsert_city(db: Session, item: dict) -> City:
    city = db.get(City, "city_" + item["name"])
    if city is None:
        city = City(id="city_" + item["name"], name=item["name"])
        db.add(city)
    center = item.get("center") or {}
    city.aliases = item.get("aliases", [])
    city.latitude = float(center.get("lat") or 0)
    city.longitude = float(center.get("lng") or 0)
    city.districts = item.get("districts", [])
    city.status = CITY_ACTIVE
    return city


def _upsert_department(db: Session, branch_id: str, name: str) -> None:
    department_id = f"{branch_id}:{name}"
    if db.get(HospitalDepartment, department_id) is not None:
        return
    db.add(
        HospitalDepartment(
            id=department_id,
            branch_id=branch_id,
            name=name,
            aliases=[],
            status=HOSPITAL_ACTIVE,
        )
    )


def _upsert_channel(db: Session, branch_id: str, index: int, item: dict) -> None:
    channel_id = f"{branch_id}:channel:{index}"
    channel = db.get(HospitalBookingChannel, channel_id)
    if channel is None:
        channel = HospitalBookingChannel(id=channel_id, branch_id=branch_id, channel_type="")
        db.add(channel)
    channel.channel_type = str(item.get("type") or item.get("channelType") or "")
    channel.official_url = str(item.get("url") or item.get("officialUrl") or "")
    channel.instructions = str(item.get("instructions") or "")
    channel.verified_by = str(item.get("verifiedBy") or "")
    channel.verified_at = _utc(item.get("verifiedAt"))


def _upsert_hospital(db: Session, item: dict, city_centers: dict) -> None:
    hospital = db.get(Hospital, item["id"])
    if hospital is None:
        hospital = Hospital(id=item["id"])
        db.add(hospital)
    hospital.name = item["name"]
    hospital.city = item.get("city", "")
    hospital.address = item.get("address", "")
    hospital.notice = item.get("notice", "")
    hospital.status = item.get("status") or (
        HOSPITAL_ACTIVE if item.get("verified", True) else "pending"
    )
    hospital.source = item.get("source", "directory.json")
    hospital.last_verified_at = _utc(item.get("lastVerifiedAt"))
    db.flush()

    branch_rows = _branches_for(item, city_centers.get(hospital.city))
    for branch_item in branch_rows:
        branch_id = branch_item.get("id") or f"{hospital.id}_main"
        branch = db.get(HospitalBranch, branch_id)
        if branch is None:
            branch = HospitalBranch(id=branch_id, hospital_id=hospital.id)
            db.add(branch)
        branch.name = branch_item.get("name") or "本部"
        branch.address = branch_item.get("address", hospital.address)
        branch.city = branch_item.get("city") or hospital.city
        branch.district = branch_item.get("district", "")
        branch.latitude = branch_item.get("latitude")
        branch.longitude = branch_item.get("longitude")
        branch.service_status = branch_item.get("serviceStatus", HOSPITAL_ACTIVE)
        branch.last_verified_at = _utc(branch_item.get("lastVerifiedAt"))
        db.flush()

        for name in branch_item.get("departments", []):
            _upsert_department(db, branch.id, name)
        for index, channel in enumerate(branch_item.get("channels", [])):
            _upsert_channel(db, branch.id, index, channel)


def _upsert_doctor(db: Session, item: dict) -> None:
    doctor = db.get(Doctor, item["id"])
    if doctor is None:
        doctor = Doctor(id=item["id"], hospital_id=item["hospitalId"])
        db.add(doctor)
    doctor.hospital_id = item["hospitalId"]
    doctor.name = item.get("name", "")
    doctor.title = item.get("title", "")
    doctor.department = item.get("department", "")


def _upsert_guide(db: Session, item: dict) -> None:
    guide = db.get(Guide, item["id"])
    if guide is None:
        guide = Guide(id=item["id"], user_id=item.get("userId") or item["id"])
        db.add(guide)
    guide.user_id = item.get("userId") or guide.user_id
    guide.name = item.get("name", "")
    guide.city = item.get("city", "")
    guide.area = item.get("area", "")
    guide.experience = item.get("experience", "")
    guide.hospital_ids = item.get("hospitalIds", [])
    guide.services = item.get("services", [])
    guide.review_status = item.get("reviewStatus", "pending")
    guide.service_status = item.get("serviceStatus", "available")
    db.flush()

    existing = {
        row.hospital_id
        for row in db.scalars(
            select(GuideHospital).where(GuideHospital.guide_id == guide.id)
        ).all()
    }
    for hospital_id in guide.hospital_ids:
        if hospital_id not in existing:
            db.add(GuideHospital(guide_id=guide.id, hospital_id=hospital_id))


def import_directory(db: Session, data: dict) -> dict:
    """把目录 JSON 导入数据库，返回各类数量。"""
    cities = data.get("cities", [])
    for item in cities:
        _upsert_city(db, item)
    db.flush()

    city_centers = {
        city.name: {"lat": city.latitude, "lng": city.longitude}
        for city in db.scalars(select(City)).all()
    }

    hospitals = data.get("hospitals", [])
    for item in hospitals:
        _upsert_hospital(db, item, city_centers)

    doctors = data.get("doctors", [])
    for item in doctors:
        _upsert_doctor(db, item)

    guides = data.get("guides", [])
    for item in guides:
        _upsert_guide(db, item)

    db.commit()
    return {
        "cities": len(cities),
        "hospitals": len(hospitals),
        "doctors": len(doctors),
        "guides": len(guides),
    }


def ensure_seeded(db: Session) -> bool:
    """库里没有医院时自动导入一次，避免开发环境空目录。"""
    if db.scalar(select(Hospital.id).limit(1)) is not None:
        return False
    import_directory(db, load_directory())
    return True
