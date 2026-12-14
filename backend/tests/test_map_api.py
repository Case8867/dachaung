"""医院地图：bbox、坐标核验、距离与订单快照。"""

from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models import HospitalBranch, Order
from tests.support import BASE, auth, create_order, make_actors


def seed_branch(hospital_id: str, lat: float | None, lng: float | None, **kwargs) -> str:
    with SessionLocal() as db:
        branch = db.scalar(select(HospitalBranch).where(HospitalBranch.hospital_id == hospital_id))
        if branch is None:
            branch = HospitalBranch(
                id=f"{hospital_id}:main",
                hospital_id=hospital_id,
                name="本部",
                city="北京市",
                address="测试地址",
            )
            db.add(branch)
        branch.latitude = lat
        branch.longitude = lng
        branch.coordinate_system = kwargs.get("system", "GCJ02")
        branch.coordinate_source = kwargs.get("source", "test")
        branch.coordinate_verified = kwargs.get("verified", True)
        branch.coordinate_verified_at = datetime(2026, 12, 1) if kwargs.get("verified", True) else None
        db.commit()
        return branch.id


def bbox_params(**overrides):
    params = {"south": 39.0, "west": 116.0, "north": 40.0, "east": 117.0, "zoom": 14}
    params.update(overrides)
    return params


def test_map_returns_only_verified_gcj02(client: TestClient):
    actors = make_actors([("owner", "usr_map_owner", "user")])
    seed_branch("hospital_pumch_bj", 39.9123, 116.4173)
    seed_branch("hospital_tongren_bj", 39.8811, 116.4199, system="UNKNOWN", verified=False)

    response = client.get(
        f"{BASE}/hospitals/map", params=bbox_params(), headers=auth(actors["owner"])
    )
    assert response.status_code == 200, response.text
    items = response.json()["data"]["items"]
    ids = {item["hospitalId"] for item in items}
    assert "hospital_pumch_bj" in ids
    assert "hospital_tongren_bj" not in ids


def test_map_excludes_out_of_bbox(client: TestClient):
    actors = make_actors([("owner", "usr_map_bbox", "user")])
    seed_branch("hospital_pumch_bj", 39.9123, 116.4173)
    response = client.get(
        f"{BASE}/hospitals/map",
        params=bbox_params(south=30, west=120, north=31, east=121),
        headers=auth(actors["owner"]),
    )
    assert response.status_code == 200
    assert response.json()["data"]["items"] == []


def test_map_distance_is_straight_line_gcj02(client: TestClient):
    actors = make_actors([("owner", "usr_map_dist", "user")])
    seed_branch("hospital_pumch_bj", 39.9123, 116.4173)
    response = client.get(
        f"{BASE}/hospitals/map",
        params=bbox_params(latitude=39.9, longitude=116.4173),
        headers=auth(actors["owner"]),
    )
    item = response.json()["data"]["items"][0]
    assert 1300 <= item["distanceMeters"] <= 1400  # 0.0123° 纬度 ≈ 1367m
    assert item["distanceType"] == "straight_line"
    assert item["distanceText"].endswith("km")


def test_map_without_origin_has_no_distance(client: TestClient):
    actors = make_actors([("owner", "usr_map_nodist", "user")])
    seed_branch("hospital_pumch_bj", 39.9123, 116.4173)
    item = client.get(
        f"{BASE}/hospitals/map", params=bbox_params(), headers=auth(actors["owner"])
    ).json()["data"]["items"][0]
    assert "distanceMeters" not in item


def test_map_rejects_invalid_bbox_and_zoom(client: TestClient):
    actors = make_actors([("owner", "usr_map_bad", "user")])
    headers = auth(actors["owner"])
    cases = [
        bbox_params(south=40.0, north=39.0),
        bbox_params(west=117.0, east=116.0),
        bbox_params(south=-100),
        bbox_params(zoom=2),
        {"south": 39, "west": 116, "north": 40, "east": 117, "limit": 0},
    ]
    for params in cases:
        response = client.get(f"{BASE}/hospitals/map", params=params, headers=headers)
        assert response.status_code == 422, (params, response.text)


def test_map_limit_caps_results(client: TestClient):
    actors = make_actors([("owner", "usr_map_limit", "user")])
    seed_branch("hospital_pumch_bj", 39.9123, 116.4173)
    seed_branch("hospital_tongren_bj", 39.8811, 116.4199, system="GCJ02", verified=True)
    data = client.get(
        f"{BASE}/hospitals/map",
        params=bbox_params(limit=1),
        headers=auth(actors["owner"]),
    ).json()["data"]
    assert len(data["items"]) == 1
    assert data["limit"] == 1
    assert data["truncated"] is True


def test_hospital_location_endpoint_and_unknown(client: TestClient):
    actors = make_actors([("owner", "usr_map_loc", "user")])
    seed_branch("hospital_pumch_bj", 39.9123, 116.4173)
    ok = client.get(
        f"{BASE}/hospitals/hospital_pumch_bj/location", headers=auth(actors["owner"])
    )
    assert ok.status_code == 200
    assert ok.json()["data"]["coordinateSystem"] == "GCJ02"

    missing = client.get(
        f"{BASE}/hospitals/hospital_pumch_bj/location".replace(
            "hospital_pumch_bj", "hospital_unknown_map"
        ),
        headers=auth(actors["owner"]),
    )
    assert missing.status_code == 200
    assert missing.json()["data"] is None


def test_order_snapshot_only_when_verified(client: TestClient):
    actors = make_actors([("owner", "usr_map_order", "user")])
    seed_branch("hospital_pumch_bj", 39.9123, 116.4173)
    order = create_order(client, actors["owner"])
    with SessionLocal() as db:
        row = db.get(Order, order["id"])
        assert row.hospital_latitude == 39.9123
        assert row.hospital_longitude == 116.4173
        assert row.hospital_coordinate_system == "GCJ02"
        assert row.hospital_branch_id



def test_branch_picker_only_calculates_distance_for_verified_coordinates(client: TestClient):
    actors = make_actors([("owner", "usr_branch_picker_distance", "user")])
    verified_id = seed_branch("hospital_pumch_bj", 39.9123, 116.4173)
    with SessionLocal() as db:
        unverified = HospitalBranch(
            id="hospital_tongren_bj:unverified",
            hospital_id="hospital_tongren_bj",
            name="未核验院区",
            city="北京市",
            address="测试未核验地址",
            latitude=39.90,
            longitude=116.40,
            coordinate_system="UNKNOWN",
            coordinate_source="legacy",
            coordinate_verified=False,
            service_status="active",
        )
        db.add(unverified)
        db.commit()

    response = client.get(
        f"{BASE}/directory/hospital-branches",
        params={"city": "北京市", "latitude": 39.9, "longitude": 116.4},
        headers=auth(actors["owner"]),
    )
    assert response.status_code == 200, response.text
    rows = response.json()["data"]
    verified = next(item for item in rows if item["branchId"] == verified_id)
    unknown = next(item for item in rows if item["branchId"] == "hospital_tongren_bj:unverified")
    assert verified["distanceText"]
    assert verified["distanceType"] == "straight_line"
    assert unknown.get("distanceText") is None
    assert unknown["hasVerifiedCoordinates"] is False
