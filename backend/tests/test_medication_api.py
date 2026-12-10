from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.core import permissions
from app.core.database import SessionLocal
from app.core.security import utcnow
from app.core.timeutil import today_local
from app.jobs import tick
from app.models import DailyReport, MedicationTask, Message, RiskEvent
from app.services import medication as med
from tests.support import BASE, auth, make_actors


@pytest.fixture
def actors() -> dict:
    return make_actors(
        [
            ("patient", "usr_med_patient", "user"),
            ("family", "usr_med_family", "user"),
            ("stranger", "usr_med_stranger", "user"),
        ]
    )


def profile_id(client: TestClient, token: str) -> str:
    return client.get(f"{BASE}/patients", headers=auth(token)).json()["data"][0]["id"]


def grant(client: TestClient, owner_token: str, patient_id: str, grantee: str, code: str) -> None:
    response = client.post(
        f"{BASE}/patients/{patient_id}/authorizations",
        json={"granteeUserId": grantee, "permissionCode": code},
        headers=auth(owner_token),
    )
    assert response.status_code == 200, response.text


def create_plan(client: TestClient, token: str, patient_id: str, **overrides) -> dict:
    payload = {
        "items": [
            {
                "drugName": "二甲双胍",
                "dose": "0.5",
                "unit": "片",
                "times": ["08:00", "20:00"],
                "timing": "餐后",
            }
        ]
    }
    payload.update(overrides)
    response = client.post(
        f"{BASE}/patients/{patient_id}/medication-plans", json=payload, headers=auth(token)
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_plan_crud_with_version_lock_and_permissions(client: TestClient, actors: dict):
    patient = profile_id(client, actors["patient"])
    plan = create_plan(client, actors["patient"], patient)
    assert plan["status"] == "ACTIVE"
    assert plan["version"] == 1
    assert plan["items"][0]["times"] == ["08:00", "20:00"]

    listed = client.get(
        f"{BASE}/patients/{patient}/medication-plans", headers=auth(actors["patient"])
    ).json()["data"]
    assert [item["id"] for item in listed] == [plan["id"]]

    stale = client.put(
        f"{BASE}/medication-plans/{plan['id']}",
        json={"version": 0, "status": "ENDED"},
        headers=auth(actors["patient"]),
    )
    assert stale.status_code == 409

    updated = client.put(
        f"{BASE}/medication-plans/{plan['id']}",
        json={"version": 1, "status": "PAUSED"},
        headers=auth(actors["patient"]),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["version"] == 2
    assert updated.json()["data"]["status"] == "PAUSED"

    denied = client.post(
        f"{BASE}/patients/{patient}/medication-plans",
        json={"items": [{"drugName": "药", "times": ["08:00"]}]},
        headers=auth(actors["family"]),
    )
    assert denied.status_code == 403

    grant(client, actors["patient"], patient, "usr_med_family", permissions.MEDICATION_MANAGE)
    allowed = client.post(
        f"{BASE}/patients/{patient}/medication-plans",
        json={"items": [{"drugName": "阿司匹林", "times": ["09:00"]}]},
        headers=auth(actors["family"]),
    )
    assert allowed.status_code == 200, allowed.text


def test_schedule_validation(client: TestClient, actors: dict):
    patient = profile_id(client, actors["patient"])
    bad_time = client.post(
        f"{BASE}/patients/{patient}/medication-plans",
        json={"items": [{"drugName": "药", "times": ["8点"]}]},
        headers=auth(actors["patient"]),
    )
    assert bad_time.status_code == 422

    no_items = client.post(
        f"{BASE}/patients/{patient}/medication-plans",
        json={"items": []},
        headers=auth(actors["patient"]),
    )
    assert no_items.status_code == 422

    no_name = client.post(
        f"{BASE}/patients/{patient}/medication-plans",
        json={"items": [{"drugName": " ", "times": ["08:00"]}]},
        headers=auth(actors["patient"]),
    )
    assert no_name.status_code == 422


def test_tasks_generation_reminders_and_patient_confirmation(client: TestClient, actors: dict):
    patient = profile_id(client, actors["patient"])
    create_plan(client, actors["patient"], patient)

    with SessionLocal() as db:
        assert med.generate_tasks(db) == 2
        assert med.generate_tasks(db) == 0  # 幂等

    tasks = client.get(
        f"{BASE}/patients/{patient}/medication-tasks", headers=auth(actors["patient"])
    ).json()["data"]
    assert [item["scheduledAt"] for item in tasks] == ["08:00", "20:00"]
    assert all(item["status"] == "PENDING_CONFIRM" for item in tasks)

    # +30 分钟二次提醒、+60 分钟通知家属；未确认不标漏服
    with SessionLocal() as db:
        first = tasks[0]["id"]
        task = db.get(MedicationTask, first)
        scheduled = task.scheduled_at
        assert med.medication_reminders(db, scheduled) == 1
        assert med.medication_reminders(db, scheduled + timedelta(minutes=30)) == 1
        assert med.medication_reminders(db, scheduled + timedelta(minutes=61)) == 1
        task = db.get(MedicationTask, first)
        assert task.status == "PENDING_CONFIRM"
        assert task.reminder_stage == 3

    # 家属只有健康查看权限时不应收到用药通知
    with SessionLocal() as db:
        assert db.query(Message).filter_by(recipient_id="usr_med_family").count() == 0
        assert db.query(Message).filter_by(recipient_id="usr_med_patient").count() >= 2

    denied = client.post(
        f"{BASE}/medication-tasks/{first}/confirm-taken", headers=auth(actors["family"])
    )
    assert denied.status_code == 403

    taken = client.post(
        f"{BASE}/medication-tasks/{first}/confirm-taken", headers=auth(actors["patient"])
    )
    assert taken.status_code == 200, taken.text
    assert taken.json()["data"]["status"] == "CONFIRMED_TAKEN"

    again = client.post(
        f"{BASE}/medication-tasks/{first}/confirm-taken", headers=auth(actors["patient"])
    )
    assert again.status_code == 200


def test_family_notified_after_one_hour_when_authorized(client: TestClient, actors: dict):
    patient = profile_id(client, actors["patient"])
    grant(client, actors["patient"], patient, "usr_med_family", permissions.DAILY_REPORT)
    create_plan(client, actors["patient"], patient)
    with SessionLocal() as db:
        med.generate_tasks(db)
        task = db.query(MedicationTask).order_by(MedicationTask.scheduled_at).first()
        scheduled = task.scheduled_at
        med.medication_reminders(db, scheduled)
        med.medication_reminders(db, scheduled + timedelta(minutes=30))
        med.medication_reminders(db, scheduled + timedelta(minutes=61))
        assert db.query(Message).filter_by(recipient_id="usr_med_family").count() == 1


def local_time(hour: int, minute: int = 0) -> datetime:
    """按"本地今天"构造 UTC 时间，避免用 `utcnow().replace(hour=…)` 在跨日时算错。"""
    day = today_local()
    return datetime(day.year, day.month, day.day, hour, minute) - timedelta(hours=8)


def test_daily_report_only_after_20_and_marks_important(client: TestClient, actors: dict):
    patient = profile_id(client, actors["patient"])
    grant(client, actors["patient"], patient, "usr_med_family", permissions.DAILY_REPORT)
    create_plan(client, actors["patient"], patient)

    with SessionLocal() as db:
        # 本地 10:00 不生成
        morning = local_time(10)
        assert med.generate_daily_reports(db, morning) == 0
        assert db.query(DailyReport).count() == 0

        evening = local_time(20)
        assert med.generate_daily_reports(db, evening) >= 1
        assert med.generate_daily_reports(db, evening) == 0  # 幂等
        report = db.query(DailyReport).filter_by(patient_id=patient).one()
        assert report.has_important_event is True
        assert report.content_json["planChanges"], "用药安排变化应标记为重要动态"

    reports = client.get(
        f"{BASE}/patients/{patient}/daily-reports", headers=auth(actors["patient"])
    ).json()["data"]
    assert reports and reports[0]["hasImportantEvent"] is True

    # 只有健康查看权限的家属读不到日报
    denied = client.get(
        f"{BASE}/patients/{patient}/daily-reports", headers=auth(actors["stranger"])
    )
    assert denied.status_code in (403, 404)


def test_daily_flow_through_jobs_tick(client: TestClient, actors: dict):
    patient = profile_id(client, actors["patient"])
    create_plan(client, actors["patient"], patient)
    with SessionLocal() as db:
        # 本地 08:01：当天任务已生成，08:00 这一档到点提醒；20:00 未到不生成日报
        result = tick(db, local_time(8, 1))
        assert result["generate_medication_tasks"] == 2
        assert result["medication_reminders"] >= 1
        assert result["generate_daily_reports"] == 0


def test_risk_event_acknowledgement(client: TestClient, actors: dict):
    patient = profile_id(client, actors["patient"])
    with SessionLocal() as db:
        event = med.record_risk_event(db, patient, "HIGH", "血压连续偏高，请联系医生", ["manual"])
        event_id = event.id

    listed = client.get(
        f"{BASE}/patients/{patient}/risk-events", headers=auth(actors["patient"])
    ).json()["data"]
    assert [item["id"] for item in listed] == [event_id]

    stranger = client.post(
        f"{BASE}/patients/{patient}/risk-events/{event_id}/ack", headers=auth(actors["stranger"])
    )
    assert stranger.status_code in (403, 404)

    acked = client.post(
        f"{BASE}/patients/{patient}/risk-events/{event_id}/ack", headers=auth(actors["patient"])
    )
    assert acked.status_code == 200, acked.text
    assert acked.json()["data"]["status"] == "ACKED"

    with SessionLocal() as db:
        assert db.get(RiskEvent, event_id).status == "ACKED"


def test_medication_requires_login(client: TestClient):
    assert client.get(f"{BASE}/patients/self/medication-plans").status_code == 401
    assert client.get(f"{BASE}/patients/self/daily-reports").status_code == 401
