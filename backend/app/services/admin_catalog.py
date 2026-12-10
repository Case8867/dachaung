"""套餐价格与抽成管理（手册 §5、§8.5、§16）。

规则：改价只能新增版本；历史订单的 `package_version_id` / `amount_cents` 快照不可变。
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.responses import ApiError
from app.core.security import utcnow
from app.core.timeutil import parse_local_datetime
from app.models import CommissionRule, ServicePackage, ServicePackageVersion
from app.models.catalog_pricing import CATALOG_ACTIVE
from app.services import pricing


def list_packages(db: Session) -> list[dict]:
    pricing.ensure_packages(db)
    packages = db.scalars(
        select(ServicePackage).order_by(ServicePackage.display_order)
    ).all()
    result = []
    for package in packages:
        versions = db.scalars(
            select(ServicePackageVersion)
            .where(ServicePackageVersion.package_id == package.id)
            .order_by(ServicePackageVersion.version.desc())
        ).all()
        result.append(
            {
                "id": package.id,
                "code": package.code,
                "name": package.name,
                "status": package.status,
                "versions": [
                    {
                        "id": row.id,
                        "version": row.version,
                        "priceCents": row.price_cents,
                        "status": row.status,
                        "effectiveFrom": row.effective_from.isoformat() + "Z",
                        "effectiveTo": row.effective_to.isoformat() + "Z"
                        if row.effective_to
                        else None,
                        "content": row.content_json or [],
                    }
                    for row in versions
                ],
            }
        )
    return result


def create_version(db: Session, package_id: str, payload: dict) -> dict:
    package = db.get(ServicePackage, package_id)
    if package is None:
        raise ApiError(404, "套餐不存在")
    try:
        price_cents = int(payload.get("priceCents") or 0)
    except (TypeError, ValueError):
        raise ApiError(422, "价格必须为整数分") from None
    if price_cents <= 0:
        raise ApiError(422, "价格必须大于 0")
    effective_from = (
        parse_local_datetime(payload["effectiveFrom"])
        if payload.get("effectiveFrom")
        else utcnow()
    )
    content = payload.get("content")
    version = pricing.set_price(db, package.code, price_cents, effective_from)
    if isinstance(content, list) and content:
        version.content_json = [str(item)[:120] for item in content]
        db.commit()
    return {
        "id": version.id,
        "packageId": package.id,
        "version": version.version,
        "priceCents": version.price_cents,
        "effectiveFrom": version.effective_from.isoformat() + "Z",
    }


def list_commission_rules(db: Session) -> list[dict]:
    rows = db.scalars(
        select(CommissionRule).order_by(CommissionRule.effective_from.desc())
    ).all()
    return [
        {
            "id": row.id,
            "rateBp": row.rate_bp,
            "rateText": f"{row.rate_bp / 100:.2f}%",
            "baseRule": row.base_rule,
            "status": row.status,
            "effectiveFrom": row.effective_from.isoformat() + "Z",
            "effectiveTo": row.effective_to.isoformat() + "Z" if row.effective_to else None,
        }
        for row in rows
    ]


def create_commission_rule(db: Session, payload: dict) -> dict:
    rate_bp = payload.get("rateBp")
    if rate_bp is None and payload.get("ratePercent") is not None:
        rate_bp = int(round(float(payload["ratePercent"]) * 100))
    try:
        rate_bp = int(rate_bp)
    except (TypeError, ValueError):
        raise ApiError(422, "抽成比例无效") from None
    if rate_bp < 0 or rate_bp > 10000:
        raise ApiError(422, "抽成比例须在 0–100% 之间")
    current = pricing.active_commission(db)
    if current is not None and current.rate_bp == rate_bp:
        raise ApiError(409, "当前抽成比例相同，无需新增版本")
    rule = pricing.set_commission(db, rate_bp)
    return {
        "id": rule.id,
        "rateBp": rule.rate_bp,
        "rateText": f"{rule.rate_bp / 100:.2f}%",
        "effectiveFrom": rule.effective_from.isoformat() + "Z",
    }
