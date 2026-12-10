"""套餐、价格版本、抽成规则（手册 §5、§8.5、§19.2）。

价格与抽成都是版本化数据：下单时把当时的价格快照进订单，
历史订单永远按当时版本核算，改价不影响已成交订单。
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.security import utcnow

PACKAGE_NORMAL = "normal"
PACKAGE_FULL = "full"

CATALOG_ACTIVE = "active"
CATALOG_DISABLED = "disabled"


class ServicePackage(Base):
    __tablename__ = "service_packages"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default=CATALOG_ACTIVE, index=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ServicePackageVersion(Base):
    __tablename__ = "service_package_versions"
    __table_args__ = (
        UniqueConstraint("package_id", "version", name="uq_package_version"),
        Index("ix_package_version_effective", "package_id", "effective_from"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    package_id: Mapped[str] = mapped_column(
        String(48), ForeignKey("service_packages.id"), index=True
    )
    version: Mapped[int] = mapped_column(Integer, default=1)
    # 手写可读的包含项，同时作为订单 service_items 快照来源
    content_json: Mapped[list] = mapped_column(JSON, default=list)
    price_cents: Mapped[int] = mapped_column(Integer)
    effective_from: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default=CATALOG_ACTIVE, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class CommissionRule(Base):
    __tablename__ = "commission_rules"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    rate_bp: Mapped[int] = mapped_column(Integer)  # 万分比：1200 = 12%
    base_rule: Mapped[str] = mapped_column(String(32), default="service_fee")
    effective_from: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default=CATALOG_ACTIVE, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
