"""就诊人档案与家庭授权（手册 §3.2、§19.1）。

把"就诊人"从账号里拆出来：

- 每个账号自动有一条 `is_self` 档案（`self_user_id` 指向本人），用于本人就诊；
- 家属代老人建档时新建 `PatientProfile`，`owner_user_id` 是建档人；
- 能不能看/能不能操作由 `FamilyAuthorization` 决定，家庭关系本身不授予权限。
"""

from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Index, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.security import utcnow

PROFILE_PENDING = "pending_confirm"
PROFILE_ACTIVE = "active"
PROFILE_MERGED = "merged"

AUTH_ACTIVE = "active"
AUTH_REVOKED = "revoked"
AUTH_EXPIRED = "expired"


class PatientProfile(Base):
    __tablename__ = "patient_profiles"
    __table_args__ = (
        UniqueConstraint("self_user_id", name="uq_patient_self_user"),
        Index("ix_patient_owner", "owner_user_id"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    owner_user_id: Mapped[str] = mapped_column(String(48), ForeignKey("users.id"), index=True)
    # 本人档案时指向该账号；代建档（老人无账号）时为空
    self_user_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    display_name: Mapped[str] = mapped_column(String(64), default="")
    relation_to_owner: Mapped[str] = mapped_column(String(16), default="self")
    gender: Mapped[str] = mapped_column(String(8), default="")
    birthday: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default=PROFILE_ACTIVE, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class FamilyAuthorization(Base):
    __tablename__ = "family_authorizations"
    __table_args__ = (
        UniqueConstraint(
            "patient_id", "grantee_user_id", "permission_code", name="uq_authorization"
        ),
        Index("ix_authorization_grantee", "grantee_user_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    patient_id: Mapped[str] = mapped_column(
        String(48), ForeignKey("patient_profiles.id"), index=True
    )
    grantee_user_id: Mapped[str] = mapped_column(String(48), ForeignKey("users.id"), index=True)
    permission_code: Mapped[str] = mapped_column(String(40), index=True)
    scope_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), default=AUTH_ACTIVE, index=True)
    granted_by_user_id: Mapped[str] = mapped_column(String(48), ForeignKey("users.id"))
    granted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    consent_version: Mapped[int] = mapped_column(default=1)
