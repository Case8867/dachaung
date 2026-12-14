from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import digest_token, new_token, utcnow
from app.models import Session as UserSession
from app.models import User


@pytest.fixture
def token() -> str:
    with SessionLocal() as db:
        user = User(id="usr_test_user", name="测试用户", role="user", phone_verified=True)
        db.add(user)
        db.flush()
        value = new_token()
        db.add(
            UserSession(
                token_digest=digest_token(value),
                user_id=user.id,
                expires_at=utcnow() + timedelta(hours=2),
            )
        )
        db.commit()
    return value


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_directory_requires_login(client: TestClient):
    assert client.get("/api/v1/directory/hospitals", params={"city": "北京"}).status_code == 401


def test_location_reverse(client: TestClient, token: str):
    response = client.get(
        "/api/v1/location/reverse",
        params={"latitude": 39.91, "longitude": 116.4},
        headers=auth(token),
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"] == {"city": "北京市", "district": ""}

    invalid = client.get(
        "/api/v1/location/reverse",
        params={"latitude": 91, "longitude": 116.4},
        headers=auth(token),
    )
    assert invalid.status_code == 422


def test_hospital_directory(client: TestClient, token: str):
    response = client.get(
        "/api/v1/directory/hospitals", params={"city": "北京"}, headers=auth(token)
    )
    assert response.status_code == 200, response.text
    hospitals = response.json()["data"]
    assert len(hospitals) == 3
    assert hospitals[0]["departments"]

    with_distance = client.get(
        "/api/v1/directory/hospitals",
        params={"city": "北京市", "latitude": 39.91, "longitude": 116.4},
        headers=auth(token),
    ).json()["data"]
    assert "distanceText" in with_distance[0]
    assert "notice" in with_distance[0]


def test_search_directory(client: TestClient, token: str):
    hospitals = client.get(
        "/api/v1/directory/search", params={"q": "协和"}, headers=auth(token)
    ).json()["data"]
    assert any(item.get("type") == "hospital" for item in hospitals)

    cities = client.get(
        "/api/v1/directory/search", params={"q": "北京"}, headers=auth(token)
    ).json()["data"]
    assert any(item.get("type") == "city" for item in cities)


def test_doctors_and_guides(client: TestClient, token: str):
    doctors = client.get(
        "/api/v1/directory/doctors",
        params={"hospitalId": "hospital_pumch_bj"},
        headers=auth(token),
    ).json()["data"]
    assert len(doctors) == 3
    filtered = client.get(
        "/api/v1/directory/doctors",
        params={"hospitalId": "hospital_pumch_bj", "department": "骨科"},
        headers=auth(token),
    ).json()["data"]
    assert [doctor["name"] for doctor in filtered] == ["王建国"]

    guides = client.get(
        "/api/v1/directory/guides", params={"city": "北京市"}, headers=auth(token)
    ).json()["data"]
    assert [guide["name"] for guide in guides] == ["周女士", "陈先生"]
    scoped = client.get(
        "/api/v1/directory/guides",
        params={"city": "北京市", "hospitalId": "hospital_tongren_bj"},
        headers=auth(token),
    ).json()["data"]
    assert [guide["name"] for guide in scoped] == ["周女士"]


def test_hospital_branches_and_booking_channels(client: TestClient, token: str):
    branches = client.get(
        "/api/v1/hospitals/hospital_pumch_bj/branches", headers=auth(token)
    ).json()["data"]
    assert len(branches) == 1
    branch = branches[0]
    assert branch["id"] == "hospital_pumch_bj_main"
    assert branch["serviceStatus"] == "active"

    departments = client.get(
        f"/api/v1/branches/{branch['id']}/departments", headers=auth(token)
    ).json()["data"]
    assert "心内科" in [item["name"] for item in departments]

    channels = client.get(
        f"/api/v1/branches/{branch['id']}/booking-channels", headers=auth(token)
    ).json()["data"]
    assert channels == []

    missing = client.get("/api/v1/branches/unknown/departments", headers=auth(token))
    assert missing.status_code == 404


def test_hospital_recommendations_prefer_nearer_branch(client: TestClient, token: str):
    data = client.get(
        "/api/v1/hospitals/recommendations",
        params={"department": "心内科", "city": "北京市", "latitude": 39.91, "longitude": 116.4},
        headers=auth(token),
    ).json()["data"]
    assert 1 <= len(data) <= 3
    assert all("心内科" in item["departments"] for item in data)
    assert data[0]["distanceText"].endswith("公里")

    limited = client.get(
        "/api/v1/hospitals/recommendations",
        params={"department": "心内科", "limit": 1},
        headers=auth(token),
    ).json()["data"]
    assert len(limited) == 1



def test_hospital_branch_picker_searches_hospital_branch_and_address(client: TestClient, token: str):
    response = client.get(
        "/api/v1/directory/hospital-branches",
        params={"city": "北京市"},
        headers=auth(token),
    )
    assert response.status_code == 200, response.text
    rows = response.json()["data"]
    assert rows
    assert all(row.get("branchId") and row.get("branchName") for row in rows)

    by_hospital = client.get(
        "/api/v1/directory/hospital-branches",
        params={"city": "北京市", "q": "协和"},
        headers=auth(token),
    ).json()["data"]
    assert any(row["hospitalName"] == "北京协和医院" for row in by_hospital)

    by_branch = client.get(
        "/api/v1/directory/hospital-branches",
        params={"city": "北京市", "q": "本部"},
        headers=auth(token),
    ).json()["data"]
    assert any(row["hospitalName"] == "北京协和医院" for row in by_branch)

    by_address = client.get(
        "/api/v1/directory/hospital-branches",
        params={"city": "北京市", "q": "帅府园"},
        headers=auth(token),
    ).json()["data"]
    assert any(row["hospitalName"] == "北京协和医院" for row in by_address)
