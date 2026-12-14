import math

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ApiError, ok
from app.models import User
from app.services import map_directory
from app.services.directory import (
    booking_channels,
    get_branch,
    list_branches,
    list_departments,
    list_doctors,
    list_guides,
    list_hospitals,
    list_hospital_branches,
    recommend_hospitals,
    reverse_city,
    search_directory,
)

router = APIRouter(tags=["directory"])


def _check_coordinate(latitude: float | None, longitude: float | None) -> None:
    if (latitude is None) != (longitude is None):
        raise ApiError(422, "经纬度必须成对传入")
    if latitude is not None and (
        not math.isfinite(latitude) or not -90 <= latitude <= 90
    ):
        raise ApiError(422, "纬度超出有效范围")
    if longitude is not None and (
        not math.isfinite(longitude) or not -180 <= longitude <= 180
    ):
        raise ApiError(422, "经度超出有效范围")


@router.get("/location/reverse")
def location_reverse(
    latitude: float = Query(...),
    longitude: float = Query(...),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    _check_coordinate(latitude, longitude)
    result = reverse_city(db, latitude, longitude)
    if not result.get("city"):
        raise ApiError(503, "定位服务暂不可用，请手动选择城市")
    return ok(result)


@router.get("/directory/hospitals")
def directory_hospitals(
    city: str = Query(..., min_length=1, max_length=60),
    latitude: float | None = Query(default=None),
    longitude: float | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    _check_coordinate(latitude, longitude)
    hospitals = list_hospitals(db, city, latitude, longitude)
    if latitude is not None:
        for hospital in hospitals:
            hospital.setdefault("notice", "距离为本地估算，实际院区请以医院信息为准")
    return ok(hospitals)


@router.get("/directory/hospital-branches")
def directory_hospital_branches(
    city: str = Query(..., min_length=1, max_length=60),
    q: str = Query(default="", max_length=60),
    latitude: float | None = Query(default=None),
    longitude: float | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    """医院选择页：每个院区独立返回；q 同时匹配医院、院区和地址。"""
    _check_coordinate(latitude, longitude)
    return ok(list_hospital_branches(db, city, q, latitude, longitude, limit))


@router.get("/hospitals/map")
def hospital_map(
    south: float = Query(..., ge=-90, le=90),
    west: float = Query(..., ge=-180, le=180),
    north: float = Query(..., ge=-90, le=90),
    east: float = Query(..., ge=-180, le=180),
    zoom: int = Query(default=14, ge=3, le=20),
    limit: int = Query(default=100, ge=1, le=200),
    latitude: float | None = Query(default=None),
    longitude: float | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    """当前视野内的正式医院（仅已核验 GCJ-02 坐标）。"""
    _check_coordinate(latitude, longitude)
    return ok(
        map_directory.map_hospitals(
            db, south, west, north, east, zoom, limit, latitude, longitude
        )
    )


@router.get("/hospitals/{hospital_id}/location")
def hospital_location(
    hospital_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    """医院主院区坐标（无已核验 GCJ-02 坐标时返回 null）。"""
    return ok(map_directory.primary_location(db, hospital_id))


@router.get("/hospitals/recommendations")
def hospital_recommendations(
    department: str = Query(default="", max_length=64),
    city: str = Query(default="", max_length=60),
    latitude: float | None = Query(default=None),
    longitude: float | None = Query(default=None),
    limit: int = Query(default=3, ge=1, le=10),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    """按科室可用性与距出发地直线距离返回首屏候选医院（手册 §6.4）。"""
    _check_coordinate(latitude, longitude)
    return ok(recommend_hospitals(db, department, city, latitude, longitude, limit))


@router.get("/directory/search")
def directory_search(
    q: str = Query(..., min_length=1, max_length=60),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    keyword = q.strip()
    if not keyword:
        raise ApiError(422, "搜索关键字不能为空")
    return ok(search_directory(db, keyword))


@router.get("/directory/doctors")
def directory_doctors(
    hospitalId: str = Query(..., min_length=1, max_length=48),
    department: str | None = Query(default=None, max_length=64),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    return ok(list_doctors(db, hospitalId, department))


@router.get("/directory/guides")
def directory_guides(
    city: str = Query(..., min_length=1, max_length=60),
    hospitalId: str | None = Query(default=None, max_length=48),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    return ok(list_guides(db, city, hospitalId))


@router.get("/hospitals/{hospital_id}/branches")
def hospital_branches(
    hospital_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    return ok(list_branches(db, hospital_id))


@router.get("/branches/{branch_id}/departments")
def branch_departments(
    branch_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    if not get_branch(db, branch_id):
        raise ApiError(404, "院区不存在")
    return ok(list_departments(db, branch_id))


@router.get("/branches/{branch_id}/booking-channels")
def branch_channels(
    branch_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    if not get_branch(db, branch_id):
        raise ApiError(404, "院区不存在")
    return ok(booking_channels(db, branch_id))
