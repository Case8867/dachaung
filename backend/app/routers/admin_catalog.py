"""套餐价格与抽成后台接口（只允许新增版本）。"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.database import get_db
from app.core.deps import require_staff
from app.core.responses import ok
from app.models import User
from app.models.admin import STAFF_ADMIN, STAFF_FINANCE, STAFF_OPERATOR
from app.services import admin_catalog as catalog_service

router = APIRouter(tags=["admin-catalog"])


@router.get("/admin/packages")
def get_packages(
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_OPERATOR, STAFF_FINANCE)),
) -> dict:
    return ok(catalog_service.list_packages(db))


@router.post("/admin/packages/{package_id}/versions")
def post_version(
    package_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_OPERATOR)),
) -> dict:
    version = catalog_service.create_version(db, package_id, payload)
    write_audit(
        db,
        user,
        "package.version.create",
        "package",
        package_id,
        purpose=str(payload.get("reason") or "新增价格版本"),
        detail={"version": version["version"], "priceCents": version["priceCents"]},
    )
    db.commit()
    return ok(version)


@router.get("/admin/commission-rules")
def get_commission_rules(
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_FINANCE, STAFF_OPERATOR)),
) -> dict:
    return ok(catalog_service.list_commission_rules(db))


@router.post("/admin/commission-rules")
def post_commission_rule(
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(STAFF_ADMIN, STAFF_FINANCE)),
) -> dict:
    rule = catalog_service.create_commission_rule(db, payload)
    write_audit(
        db,
        user,
        "commission.create",
        "commission",
        rule["id"],
        purpose=str(payload.get("reason") or "调整平台抽成"),
        detail={"rateBp": rule["rateBp"]},
    )
    db.commit()
    return ok(rule)
