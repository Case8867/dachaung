"""财务流水与系统管理接口。"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.database import get_db
from app.core.deps import require_staff
from app.core.responses import ok
from app.models import User
from app.models.admin import STAFF_ADMIN, STAFF_AUDITOR, STAFF_FINANCE
from app.services import admin_finance as finance_service

router = APIRouter(tags=["admin-finance"])


@router.get("/admin/payments")
def get_payments(
    order_id: str = Query(default="", alias="orderId", max_length=48),
    status: str = Query(default="", max_length=24),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_FINANCE)),
) -> dict:
    return ok(finance_service.list_payments(db, order_id, status, limit, offset))


@router.get("/admin/refunds")
def get_refunds(
    order_id: str = Query(default="", alias="orderId", max_length=48),
    status: str = Query(default="", max_length=24),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_FINANCE)),
) -> dict:
    return ok(finance_service.list_refunds(db, order_id, status, limit, offset))


@router.get("/admin/staff")
def get_staff(
    keyword: str = Query(default="", max_length=60),
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_AUDITOR)),
) -> dict:
    return ok(finance_service.list_staff(db, keyword))


@router.post("/admin/staff/{user_id}/role")
def post_staff_role(
    user_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN)),
) -> dict:
    result = finance_service.set_staff_role(db, user, user_id, payload)
    write_audit(
        db,
        user,
        "staff.role.update",
        "user",
        user_id,
        purpose=str(payload.get("reason") or "调整员工岗位"),
        detail={"staffRole": result["staffRole"]},
    )
    db.commit()
    return ok(result)


@router.get("/admin/system-info")
def get_system_info(
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_FINANCE, STAFF_AUDITOR)),
) -> dict:
    return ok(finance_service.system_info())
