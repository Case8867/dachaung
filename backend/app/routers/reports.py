"""健康日报与风险提醒（手册 §14、§15）。"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ok
from app.models import User
from app.services import medication as med

router = APIRouter(tags=["reports"])


@router.get("/patients/{patient_id}/daily-reports")
def get_daily_reports(
    patient_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(med.list_reports(db, user, patient_id))


@router.get("/patients/{patient_id}/risk-events")
def get_risk_events(
    patient_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(med.list_risk_events(db, user, patient_id))


@router.post("/patients/{patient_id}/risk-events/{event_id}/ack")
def post_risk_ack(
    patient_id: str,
    event_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(med.ack_risk_event(db, user, patient_id, event_id))
