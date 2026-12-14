"""医院地图查询与坐标快照（M7.2.3）。

规则：
- 只返回正式、生效、坐标已核验为 GCJ-02 的院区；
- 未核验/UNKNOWN/WGS84/BD09 的坐标一律不进入地图；
- 距离只在用户与医院坐标都有效时计算，返回米，且注明是直线距离；
- 每个已核验院区独立作为 Marker；同一家医院的不同院区不可合并。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.geo import GCJ02, haversine_meters, valid_point
from app.core.responses import ApiError
from app.models import Hospital, HospitalBranch

MAP_LIMIT_MAX = 200


def verified_branches(db: Session, hospital_ids: list[str] | None = None, limit: int = 200):
    stmt = (
        select(HospitalBranch, Hospital)
        .join(Hospital, Hospital.id == HospitalBranch.hospital_id)
        .where(
            Hospital.status == "active",
            HospitalBranch.service_status == "active",
            HospitalBranch.coordinate_system == GCJ02,
            HospitalBranch.coordinate_verified.is_(True),
            HospitalBranch.latitude.is_not(None),
            HospitalBranch.longitude.is_not(None),
        )
        .order_by(HospitalBranch.id)
        .limit(limit)
    )
    if hospital_ids:
        stmt = stmt.where(HospitalBranch.hospital_id.in_(hospital_ids))
    return db.execute(stmt).all()


def branch_location(db: Session, branch_id: str) -> dict | None:
    """读取明确选择的院区；院区身份始终返回，坐标仅在已核验 GCJ-02 时返回。"""
    branch = db.get(HospitalBranch, branch_id) if branch_id else None
    if not branch or branch.service_status != "active":
        return None
    hospital = db.get(Hospital, branch.hospital_id)
    if not hospital or hospital.status != "active":
        return None
    result = {
        "hospitalId": hospital.id,
        "hospitalName": hospital.name,
        "branchId": branch.id,
        "branchName": branch.name,
        "address": branch.address or hospital.address,
        "city": branch.city or hospital.city,
    }
    if (
        branch.coordinate_system == GCJ02
        and branch.coordinate_verified
        and valid_point(branch.latitude, branch.longitude)
    ):
        result.update({
            "latitude": branch.latitude,
            "longitude": branch.longitude,
            "coordinateSystem": GCJ02,
        })
    return result


def branch_location(db: Session, branch_id: str) -> dict | None:
    """读取明确选择的院区；坐标仅在 GCJ-02 且已核验时返回。"""
    branch = db.get(HospitalBranch, branch_id) if branch_id else None
    if not branch or branch.service_status != "active":
        return None
    hospital = db.get(Hospital, branch.hospital_id)
    if not hospital or hospital.status != "active":
        return None
    result = {
        "hospitalId": hospital.id,
        "hospitalName": hospital.name,
        "branchId": branch.id,
        "branchName": branch.name,
        "address": branch.address or hospital.address,
        "city": branch.city or hospital.city,
    }
    if (
        branch.coordinate_system == GCJ02
        and branch.coordinate_verified
        and valid_point(branch.latitude, branch.longitude)
    ):
        result.update({
            "latitude": branch.latitude,
            "longitude": branch.longitude,
            "coordinateSystem": GCJ02,
        })
    return result



def primary_location(db: Session, hospital_id: str) -> dict | None:
    rows = verified_branches(db, [hospital_id], limit=50)
    if not rows:
        return None
    branch, hospital = rows[0]
    if not valid_point(branch.latitude, branch.longitude):
        return None
    return {
        "hospitalId": hospital.id,
        "hospitalName": hospital.name,
        "branchId": branch.id,
        "branchName": branch.name,
        "address": branch.address or hospital.address,
        "city": branch.city or hospital.city,
        "latitude": branch.latitude,
        "longitude": branch.longitude,
        "coordinateSystem": branch.coordinate_system,
        "verifiedAt": branch.coordinate_verified_at.isoformat() + "Z"
        if branch.coordinate_verified_at
        else None,
    }


def _validate_bbox(south: float, west: float, north: float, east: float) -> None:
    for name, value, low, high in (
        ("south", south, -90, 90),
        ("north", north, -90, 90),
        ("west", west, -180, 180),
        ("east", east, -180, 180),
    ):
        if not (low <= value <= high):
            raise ApiError(422, f"{name} 超出合法经纬度范围")
    if south >= north:
        raise ApiError(422, "south 必须小于 north")
    if west >= east:
        raise ApiError(422, "west 必须小于 east（不支持跨 180 度经线）")


def map_hospitals(
    db: Session,
    south: float,
    west: float,
    north: float,
    east: float,
    zoom: int = 14,
    limit: int | None = None,
    origin_lat: float | None = None,
    origin_lng: float | None = None,
) -> dict:
    _validate_bbox(south, west, north, east)
    if not (3 <= zoom <= 20):
        raise ApiError(422, "zoom 必须在 3–20 之间")
    settings = get_settings()
    cap = int(getattr(settings, "map_marker_limit", 100) or 100)
    requested = limit if limit is not None else cap
    if requested <= 0:
        raise ApiError(422, "limit 必须大于 0")
    limit_value = min(requested, cap, MAP_LIMIT_MAX)

    stmt = (
        select(HospitalBranch, Hospital)
        .join(Hospital, Hospital.id == HospitalBranch.hospital_id)
        .where(
            Hospital.status == "active",
            HospitalBranch.service_status == "active",
            HospitalBranch.coordinate_system == GCJ02,
            HospitalBranch.coordinate_verified.is_(True),
            HospitalBranch.latitude >= south,
            HospitalBranch.latitude <= north,
            HospitalBranch.longitude >= west,
            HospitalBranch.longitude <= east,
        )
        .order_by(HospitalBranch.latitude, HospitalBranch.longitude)
        .limit(limit_value + 1)
    )
    rows = db.execute(stmt).all()

    items: list[dict] = []
    origin_ok = valid_point(origin_lat, origin_lng)
    for branch, hospital in rows:
        if not valid_point(branch.latitude, branch.longitude):
            continue
        entry = {
            "hospitalId": hospital.id,
            "name": hospital.name,
            "address": branch.address or hospital.address,
            "city": branch.city or hospital.city,
            "branchId": branch.id,
            "branchName": branch.name,
            "latitude": branch.latitude,
            "longitude": branch.longitude,
            "coordinateSystem": branch.coordinate_system,
        }
        if origin_ok:
            meters = haversine_meters(origin_lat, origin_lng, branch.latitude, branch.longitude)
            entry["distanceMeters"] = int(round(meters))
            entry["distanceText"] = (
                f"{entry['distanceMeters']}m"
                if meters < 1000
                else f"{meters / 1000:.1f}km"
            )
            entry["distanceType"] = "straight_line"
        items.append(entry)
        if len(items) >= limit_value:
            break

    truncated = len(rows) > limit_value
    return {
        "items": items,
        "total": len(items),
        "limit": limit_value,
        "truncated": truncated,
        "zoom": zoom,
        "hint": "当前视野内医院较多，请放大地图查看更多" if truncated and zoom < 15 else "",
    }
