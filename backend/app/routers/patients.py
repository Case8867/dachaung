"""就诊人与家庭授权接口（手册 §3、§20.2）。"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ok
from app.models import User
from app.services import patients

router = APIRouter(tags=["patients"])


@router.get("/patients")
def get_patients(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict:
    return ok(patients.list_accessible_patients(db, user))


@router.post("/patients")
def post_patient(
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(patients.create_profile(db, user, payload))


@router.get("/patients/{patient_id}")
def get_patient(
    patient_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(patients.get_profile(db, user, patient_id))


@router.get("/patients/{patient_id}/authorizations")
def get_authorizations(
    patient_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(patients.list_authorizations(db, user, patient_id))


@router.post("/patients/{patient_id}/authorizations")
def post_authorization(
    patient_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(patients.grant(db, user, patient_id, payload))


@router.delete("/patients/{patient_id}/authorizations/{authorization_id}")
def delete_authorization(
    patient_id: str,
    authorization_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(patients.revoke(db, user, patient_id, authorization_id))
