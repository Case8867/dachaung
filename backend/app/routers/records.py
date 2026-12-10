from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ok
from app.core.serialize import serialize_record
from app.models import User
from app.schemas.records import CreateRecordRequest
from app.services.records import (
    create_json_record,
    get_record,
    list_patient_records,
    list_records,
    read_download,
    upload_record,
)

router = APIRouter(tags=["records"])


@router.get("/records/files/{storage_key}")
def read_record_file(
    storage_key: str,
    token: str = Query(default=""),
    db: Session = Depends(get_db),
) -> Response:
    data, content_type = read_download(db, storage_key, token)
    return Response(
        content=data,
        media_type=content_type,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/records")
def get_records(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    records = list_records(db, user)
    return ok([serialize_record(record) for record in records])


@router.get("/patients/{patient_id}/records")
def get_patient_records(
    patient_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """按就诊人查看已归档资料：本人或持有效 HEALTH_VIEW 且绑定有效的家属。"""
    records = list_patient_records(db, user, patient_id)
    return ok([serialize_record(record) for record in records])


@router.post("/records")
def post_record(
    payload: CreateRecordRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """仅元数据、无图片的资料条目（前端 store.addRecord 在 api 模式下使用）。"""
    record = create_json_record(
        db,
        user,
        payload.title,
        payload.hospital,
        payload.patient_name,
        payload.record_date,
        payload.patient_id,
    )
    return ok(serialize_record(record))


@router.post("/records/upload")
async def post_record_upload(
    file: UploadFile = File(...),
    title: str = Form(...),
    visit_date: str = Form(..., alias="visitDate"),
    patient_id: str = Form(default="", alias="patientId"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    data = await file.read()
    record = upload_record(db, user, title, data, visit_date, patient_id)
    return ok(serialize_record(record))


@router.get("/records/{record_id}")
def get_record_detail(
    record_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    record, preview_url = get_record(db, user, record_id)
    return ok(serialize_record(record, preview_url))
