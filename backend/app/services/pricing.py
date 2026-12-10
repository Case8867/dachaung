"""套餐与价格（手册 §5、§8.5）。

- 套餐只定义"卖什么"，价格在 `service_package_versions` 里按版本生效；
- 下单时把当时版本的价格快照进订单，改价不影响已成交订单；
- 价格未配置时**拒绝下单**，不写死示例价格（手册 §26）。
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.responses import ApiError
from app.core.security import new_id, utcnow
from app.models import CommissionRule, ServicePackage, ServicePackageVersion
from app.models.catalog_pricing import CATALOG_ACTIVE, PACKAGE_FULL, PACKAGE_NORMAL

PACKAGE_CONTENT = {
    PACKAGE_NORMAL: [
        "约定地点见面",
        "协助官方渠道预约挂号",
        "现场报到/取号",
        "排队候诊陪同",
        "陪同医生问诊",
        "医嘱与注意事项记录",
        "常规取药协助",
        "后续复诊事项记录",
    ],
    PACKAGE_FULL: [
        "约定地点见面",
        "协助官方渠道预约挂号",
        "现场报到/取号",
        "排队候诊陪同",
        "陪同医生问诊",
        "医嘱与注意事项记录",
        "常规取药协助",
        "检查科室引导",
        "检查排队与候检",
        "检查陪同",
        "检查报告领取/交接",
        "后续复诊事项记录",
    ],
}

PACKAGE_NAMES = {PACKAGE_NORMAL: "普通门诊陪诊", PACKAGE_FULL: "全程陪诊"}


def ensure_packages(db: Session) -> None:
    """幂等创建两个套餐定义（不含价格）。"""
    for index, code in enumerate((PACKAGE_NORMAL, PACKAGE_FULL)):
        package = db.scalar(select(ServicePackage).where(ServicePackage.code == code))
        if package is None:
            db.add(
                ServicePackage(
                    id="pkg_" + code,
                    code=code,
                    name=PACKAGE_NAMES[code],
                    display_order=index,
                    status=CATALOG_ACTIVE,
                )
            )
    db.commit()


def current_version(db: Session, package_id: str) -> ServicePackageVersion:
    """取套餐当前生效的价格版本；没有可用价格时拒绝。"""
    package = db.get(ServicePackage, package_id) if package_id else None
    if package is None:
        package = db.scalar(
            select(ServicePackage).where(ServicePackage.code == package_id)
        )
    if package is None or package.status != CATALOG_ACTIVE:
        raise ApiError(422, "套餐不可用")

    now = utcnow()
    version = db.scalar(
        select(ServicePackageVersion)
        .where(
            ServicePackageVersion.package_id == package.id,
            ServicePackageVersion.status == CATALOG_ACTIVE,
            ServicePackageVersion.effective_from <= now,
            (ServicePackageVersion.effective_to.is_(None))
            | (ServicePackageVersion.effective_to > now),
        )
        .order_by(ServicePackageVersion.version.desc())
    )
    if version is None or version.price_cents <= 0:
        raise ApiError(409, "套餐价格尚未配置，暂不可下单")
    return version


def quote(db: Session, package_id: str) -> dict:
    package = db.scalar(
        select(ServicePackage).where(
            (ServicePackage.id == package_id) | (ServicePackage.code == package_id)
        )
    )
    if package is None:
        raise ApiError(422, "套餐不可用")
    version = current_version(db, package.id)
    return {
        "packageId": package.id,
        "packageCode": package.code,
        "packageName": package.name,
        "versionId": version.id,
        "version": version.version,
        "priceCents": version.price_cents,
        "priceText": f"{version.price_cents / 100:.2f}",
        "content": version.content_json or PACKAGE_CONTENT.get(package.code, []),
    }


def list_packages(db: Session) -> list[dict]:
    rows = db.scalars(
        select(ServicePackage)
        .where(ServicePackage.status == CATALOG_ACTIVE)
        .order_by(ServicePackage.display_order)
    ).all()
    result = []
    for package in rows:
        try:
            item = quote(db, package.id)
        except ApiError:
            # 价格未配置时仍然展示套餐，但标记为不可下单
            item = {
                "packageId": package.id,
                "packageCode": package.code,
                "packageName": package.name,
                "versionId": "",
                "version": 0,
                "priceCents": 0,
                "priceText": "",
                "content": PACKAGE_CONTENT.get(package.code, []),
                "available": False,
            }
        else:
            item["available"] = True
        result.append(item)
    return result


def set_price(
    db: Session, package_code: str, price_cents: int, effective_from=None
) -> ServicePackageVersion:
    """运营/脚本设置价格：新建一个版本，旧版本保留历史。"""
    from app.core.money import require_positive_cents

    ensure_packages(db)
    package = db.scalar(select(ServicePackage).where(ServicePackage.code == package_code))
    if package is None:
        raise ApiError(422, "套餐不存在")
    require_positive_cents(price_cents, "套餐价格无效")
    latest = db.scalar(
        select(ServicePackageVersion)
        .where(ServicePackageVersion.package_id == package.id)
        .order_by(ServicePackageVersion.version.desc())
    )
    started = effective_from or utcnow()
    if latest is not None and latest.effective_to is None:
        latest.effective_to = started
    version = ServicePackageVersion(
        id=new_id("pkgver"),
        package_id=package.id,
        version=(latest.version + 1) if latest else 1,
        content_json=PACKAGE_CONTENT.get(package_code, []),
        price_cents=price_cents,
        effective_from=started,
    )
    db.add(version)
    db.commit()
    return version


def active_commission(db: Session) -> CommissionRule | None:
    now = utcnow()
    return db.scalar(
        select(CommissionRule)
        .where(
            CommissionRule.status == CATALOG_ACTIVE,
            CommissionRule.effective_from <= now,
            (CommissionRule.effective_to.is_(None)) | (CommissionRule.effective_to > now),
        )
        .order_by(CommissionRule.effective_from.desc())
    )


def set_commission(db: Session, rate_bp: int) -> CommissionRule:
    if not 0 <= rate_bp <= 10000:
        raise ApiError(422, "抽成比例无效")
    now = utcnow()
    current = active_commission(db)
    if current is not None and current.effective_to is None:
        current.effective_to = now
    rule = CommissionRule(
        id=new_id("commission"),
        rate_bp=rate_bp,
        effective_from=now,
    )
    db.add(rule)
    db.commit()
    return rule
