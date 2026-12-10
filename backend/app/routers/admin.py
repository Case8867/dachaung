"""后台运营接口（`/api/v1/admin`）：工作台、订单、售后、人工更换、投诉、退款、结算、审计。"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_staff
from app.core.responses import ok
from app.models import User
from app.models.admin import (
    STAFF_ADMIN,
    STAFF_AUDITOR,
    STAFF_FINANCE,
    STAFF_OPERATOR,
    STAFF_SUPPORT,
)
from app.services import admin as admin_service

router = APIRouter(tags=["admin"])

OPS = (STAFF_ADMIN, STAFF_OPERATOR, STAFF_SUPPORT, STAFF_FINANCE)


@router.get("/admin/dashboard")
def get_dashboard(
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*OPS)),
) -> dict:
    return ok(admin_service.dashboard(db))


@router.get("/admin/orders")
def get_orders(
    status: str = Query(default="", max_length=32),
    keyword: str = Query(default="", max_length=60),
    city: str = Query(default="", max_length=60),
    date_from: str = Query(default="", alias="dateFrom", max_length=10),
    date_to: str = Query(default="", alias="dateTo", max_length=10),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*OPS)),
) -> dict:
    return ok(
        admin_service.list_orders(
            db, user, status, limit, offset, keyword, city, date_from, date_to
        )
    )


@router.get("/admin/orders/{order_id}")
def get_order_detail(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*OPS)),
) -> dict:
    return ok(admin_service.get_order_detail(db, user, order_id))


@router.get("/admin/after-sales/late-orders")
def get_late_orders(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_OPERATOR, STAFF_SUPPORT)),
) -> dict:
    return ok(admin_service.list_late_orders(db, user, limit))


@router.get("/admin/after-sales/rematches")
def get_rematches(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_OPERATOR, STAFF_SUPPORT)),
) -> dict:
    return ok(admin_service.list_rematches(db, user, limit))


@router.get("/admin/orders/{order_id}/replacement-requests")
def get_replacements(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_OPERATOR, STAFF_SUPPORT)),
) -> dict:
    return ok(admin_service.list_replacements(db, order_id))


@router.post("/admin/orders/{order_id}/replacement-requests")
def post_replacement(
    order_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_OPERATOR, STAFF_SUPPORT)),
) -> dict:
    return ok(admin_service.propose_replacement(db, user, order_id, payload))


@router.get("/admin/after-sales/aftersale-orders")
def get_aftersale_orders(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_OPERATOR, STAFF_SUPPORT)),
) -> dict:
    return ok(admin_service.list_aftersale_orders(db, limit))


@router.post("/admin/orders/{order_id}/aftersale/resolve")
def post_resolve_aftersale(
    order_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_OPERATOR, STAFF_SUPPORT)),
) -> dict:
    return ok(admin_service.resolve_aftersale(db, user, order_id, payload))


@router.get("/admin/recoveries")
def get_recoveries(
    status: str = Query(default="", max_length=16),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_FINANCE)),
) -> dict:
    return ok(admin_service.list_recoveries(db, status, limit))


@router.post("/admin/recoveries/{recovery_id}/recover")
def post_recover(
    recovery_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_FINANCE)),
) -> dict:
    return ok(admin_service.recover_item(db, user, recovery_id, payload))


@router.get("/admin/complaints")
def get_complaints(
    status: str = Query(default="", max_length=16),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_SUPPORT, STAFF_OPERATOR)),
) -> dict:
    return ok(admin_service.list_complaints(db, status, limit))


@router.post("/admin/complaints/{complaint_id}/resolve")
def post_resolve_complaint(
    complaint_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_SUPPORT, STAFF_OPERATOR)),
) -> dict:
    return ok(admin_service.resolve_complaint(db, user, complaint_id, payload))


@router.post("/admin/orders/{order_id}/refunds")
def post_manual_refund(
    order_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_FINANCE, STAFF_SUPPORT)),
) -> dict:
    return ok(admin_service.manual_refund(db, user, order_id, payload))


@router.get("/admin/settlements")
def get_settlements(
    status: str = Query(default="", max_length=24),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_FINANCE)),
) -> dict:
    return ok(admin_service.list_settlements(db, status, limit))


@router.post("/admin/settlements/{settlement_id}/payout")
def post_settlement_payout(
    settlement_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_FINANCE)),
) -> dict:
    return ok(admin_service.record_payout(db, user, settlement_id, payload))


@router.post("/admin/settlements/{settlement_id}/status")
def post_settlement_status(
    settlement_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_FINANCE)),
) -> dict:
    return ok(admin_service.update_settlement(db, user, settlement_id, payload))


@router.get("/admin/audit-logs")
def get_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_AUDITOR)),
) -> dict:
    return ok(admin_service.list_audit_logs(db, limit))
