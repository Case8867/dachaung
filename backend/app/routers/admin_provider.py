"""陪诊师后台接口（审核、资质、培训、违规、服务状态）。"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.database import get_db
from app.core.deps import require_staff
from app.core.responses import ok
from app.models import User
from app.models.admin import STAFF_ADMIN, STAFF_OPERATOR, STAFF_SUPPORT
from app.services import admin_provider as provider_service

router = APIRouter(tags=["admin-provider"])

MANAGERS = (STAFF_ADMIN, STAFF_OPERATOR)


@router.get("/admin/providers")
def get_providers(
    status: str = Query(default="", max_length=16),
    keyword: str = Query(default="", max_length=60),
    limit: int = Query(default=100, ge=1, le=300),
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_OPERATOR, STAFF_SUPPORT)),
) -> dict:
    return ok(provider_service.list_providers(db, status, keyword, limit))


@router.get("/admin/providers/{provider_id}")
def get_provider(
    provider_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_OPERATOR, STAFF_SUPPORT)),
) -> dict:
    return ok(provider_service.get_provider(db, provider_id))


@router.post("/admin/providers/{provider_id}/review")
def post_review(
    provider_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*MANAGERS)),
) -> dict:
    provider = provider_service.review_provider(db, user, provider_id, payload)
    write_audit(
        db,
        user,
        "provider.review",
        "provider",
        provider_id,
        purpose=str(payload.get("reason") or "陪诊师审核"),
        detail={"reviewStatus": provider["reviewStatus"]},
    )
    db.commit()
    return ok(provider)


@router.patch("/admin/providers/{provider_id}")
def patch_provider(
    provider_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*MANAGERS)),
) -> dict:
    provider = provider_service.update_provider(db, user, provider_id, payload)
    write_audit(
        db,
        user,
        "provider.update",
        "provider",
        provider_id,
        purpose="调整陪诊师资料/服务状态",
        detail={"serviceStatus": provider["serviceStatus"]},
    )
    db.commit()
    return ok(provider)


@router.post("/admin/providers/{provider_id}/credentials")
def post_credential(
    provider_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*MANAGERS)),
) -> dict:
    credential = provider_service.add_credential(db, user, provider_id, payload)
    write_audit(
        db, user, "provider.credential.create", "provider", provider_id, purpose="新增资质"
    )
    db.commit()
    return ok(credential)


@router.post("/admin/credentials/{credential_id}/review")
def post_credential_review(
    credential_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*MANAGERS)),
) -> dict:
    result = provider_service.review_credential(db, user, credential_id, payload)
    write_audit(
        db,
        user,
        "provider.credential.review",
        "credential",
        credential_id,
        purpose=str(payload.get("note") or "资质审核"),
        detail={"status": result["status"]},
    )
    db.commit()
    return ok(result)


@router.post("/admin/providers/{provider_id}/trainings")
def post_training(
    provider_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*MANAGERS)),
) -> dict:
    record = provider_service.add_training(db, user, provider_id, payload)
    write_audit(
        db, user, "provider.training.create", "provider", provider_id, purpose="录入培训记录"
    )
    db.commit()
    return ok(record)


@router.post("/admin/providers/{provider_id}/violations")
def post_violation(
    provider_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*MANAGERS)),
) -> dict:
    violation = provider_service.add_violation(db, user, provider_id, payload)
    write_audit(
        db,
        user,
        "provider.violation.create",
        "provider",
        provider_id,
        purpose=str(payload.get("description") or "违规记录"),
    )
    db.commit()
    return ok(violation)


@router.get("/admin/providers/{provider_id}/violations")
def get_violations(
    provider_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_OPERATOR, STAFF_SUPPORT)),
) -> dict:
    return ok(provider_service.list_violations(db, provider_id))
