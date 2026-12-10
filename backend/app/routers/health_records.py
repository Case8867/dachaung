"""健康档案上传与待确认夹接口（手册 §11、§20.6）。"""

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ok
from app.models import User
from app.services import health_records as health

router = APIRouter(tags=["health-records"])


@router.post("/upload-batches")
def post_batch(
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(health.create_batch(db, user, payload))


@router.post("/upload-batches/{batch_id}/images")
async def post_batch_image(
    batch_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    data = await file.read()
    return ok(health.add_image(db, user, batch_id, data))


@router.get("/upload-batches/{batch_id}/recognition-result")
def get_recognition(
    batch_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(health.recognition_result(db, user, batch_id))


@router.post("/upload-batches/{batch_id}/confirm")
def post_batch_confirm(
    batch_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(health.confirm_batch(db, user, batch_id, payload))


@router.get("/patients/{patient_id}/records/pending")
def get_pending_records(
    patient_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(health.list_pending(db, user, patient_id))


@router.put("/records/{record_id}/metadata")
def put_record_metadata(
    record_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(health.update_metadata(db, user, record_id, payload))


@router.post("/records/{record_id}/merge-images")
def post_merge_images(
    record_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(health.merge_images(db, user, record_id, list(payload.get("imageIds") or [])))


@router.post("/records/{record_id}/split-images")
def post_split_images(
    record_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(health.split_images(db, user, record_id, list(payload.get("imageIds") or [])))


@router.post("/records/{record_id}/confirm")
def post_confirm_record(
    record_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(health.confirm_record(db, user, record_id))
