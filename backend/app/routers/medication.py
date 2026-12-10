"""用药计划、服药任务（手册 §13、§20.6）。"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ok
from app.models import User
from app.services import medication as med

router = APIRouter(tags=["medication"])


@router.get("/patients/{patient_id}/medication-plans")
def get_plans(
    patient_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(med.list_plans(db, user, patient_id))


@router.post("/patients/{patient_id}/medication-plans")
def post_plan(
    patient_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(med.create_plan(db, user, patient_id, payload))


@router.put("/medication-plans/{plan_id}")
def put_plan(
    plan_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(med.update_plan(db, user, plan_id, payload))


@router.get("/patients/{patient_id}/medication-tasks")
def get_tasks(
    patient_id: str,
    day: str = Query(default="", max_length=10),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(med.list_tasks(db, user, patient_id, day))


@router.post("/medication-tasks/{task_id}/confirm-taken")
def post_confirm_taken(
    task_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(med.confirm_taken(db, user, task_id))
