"""医院目录、陪诊师目录（手册 §6、§9、§19.2）。

目录以 `data/directory.json` 为导入源，运行时一律读数据库：
这样核验时间、状态、坐标、院区、科室、挂号渠道都能被后台维护，
`scripts/seed_catalog.py` 负责幂等导入。
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.security import utcnow

CITY_ACTIVE = "active"
HOSPITAL_ACTIVE = "active"


class City(Base):
    __tablename__ = "cities"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    latitude: Mapped[float] = mapped_column(Float, default=0)
    longitude: Mapped[float] = mapped_column(Float, default=0)
    districts: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default=CITY_ACTIVE, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Hospital(Base):
    __tablename__ = "hospitals"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), index=True)
    city: Mapped[str] = mapped_column(String(60), index=True)
    address: Mapped[str] = mapped_column(String(255), default="")
    notice: Mapped[str] = mapped_column(String(255), default="")
    status: Mapped[str] = mapped_column(String(16), default=HOSPITAL_ACTIVE, index=True)
    source: Mapped[str] = mapped_column(String(120), default="")
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class HospitalBranch(Base):
    __tablename__ = "hospital_branches"
    __table_args__ = (UniqueConstraint("hospital_id", "name", name="uq_branch_name"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    hospital_id: Mapped[str] = mapped_column(
        String(48), ForeignKey("hospitals.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(64), default="本部")
    address: Mapped[str] = mapped_column(String(255), default="")
    city: Mapped[str] = mapped_column(String(60), index=True)
    district: Mapped[str] = mapped_column(String(60), default="")
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    # 坐标系治理：只有 GCJ02 + verified 才允许进入地图
    coordinate_system: Mapped[str] = mapped_column(String(16), default="UNKNOWN")
    coordinate_source: Mapped[str] = mapped_column(String(64), default="")
    coordinate_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    coordinate_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )
    service_status: Mapped[str] = mapped_column(String(16), default=HOSPITAL_ACTIVE, index=True)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class HospitalDepartment(Base):
    __tablename__ = "hospital_departments"
    __table_args__ = (
        UniqueConstraint("branch_id", "name", name="uq_department_name"),
        Index("ix_department_branch", "branch_id", "name"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    branch_id: Mapped[str] = mapped_column(
        String(48), ForeignKey("hospital_branches.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(64))
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default=HOSPITAL_ACTIVE, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class HospitalBookingChannel(Base):
    __tablename__ = "hospital_booking_channels"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    branch_id: Mapped[str] = mapped_column(
        String(48), ForeignKey("hospital_branches.id"), index=True
    )
    channel_type: Mapped[str] = mapped_column(String(32))
    official_url: Mapped[str] = mapped_column(String(255), default="")
    instructions: Mapped[str] = mapped_column(String(255), default="")
    verified_by: Mapped[str] = mapped_column(String(64), default="")
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Doctor(Base):
    __tablename__ = "doctors"
    __table_args__ = (Index("ix_doctor_hospital_department", "hospital_id", "department"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    hospital_id: Mapped[str] = mapped_column(String(48), ForeignKey("hospitals.id"), index=True)
    name: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(64), default="")
    department: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Guide(Base):
    __tablename__ = "guides"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(48), ForeignKey("users.id"), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(64), default="")
    city: Mapped[str] = mapped_column(String(60), index=True)
    area: Mapped[str] = mapped_column(String(128), default="")
    experience: Mapped[str] = mapped_column(String(255), default="")
    hospital_ids: Mapped[list] = mapped_column(JSON, default=list)
    services: Mapped[list] = mapped_column(JSON, default=list)
    review_status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    service_status: Mapped[str] = mapped_column(String(16), default="available", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class GuideHospital(Base):
    __tablename__ = "guide_hospitals"
    __table_args__ = (UniqueConstraint("guide_id", "hospital_id", name="uq_guide_hospital"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    guide_id: Mapped[str] = mapped_column(String(48), ForeignKey("guides.id"), index=True)
    hospital_id: Mapped[str] = mapped_column(String(48), ForeignKey("hospitals.id"), index=True)
