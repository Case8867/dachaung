"""后台运营最小集：员工角色与审计日志（手册 §16、§23）。

本仓库不建后台 Web；后台能力以 `/admin/v1` 接口 + `scripts/` 运维脚本提供。
健康资料正文默认不返回，审计日志记录谁在什么时候做了什么。
"""

from datetime import datetime

from sqlalchemy import DateTime, Index, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.security import utcnow

# 员工角色（与用户角色 user/guide 分离，存 users.staff_role）
STAFF_ADMIN = "admin"
STAFF_OPERATOR = "operator"
STAFF_SUPPORT = "support"
STAFF_FINANCE = "finance"
STAFF_AUDITOR = "auditor"

STAFF_ROLES = (STAFF_ADMIN, STAFF_OPERATOR, STAFF_SUPPORT, STAFF_FINANCE, STAFF_AUDITOR)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_actor", "actor_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    actor_id: Mapped[str] = mapped_column(String(48), index=True)
    actor_role: Mapped[str] = mapped_column(String(32), default="")
    action: Mapped[str] = mapped_column(String(64), index=True)
    resource_type: Mapped[str] = mapped_column(String(32), default="")
    resource_id: Mapped[str] = mapped_column(String(48), default="", index=True)
    purpose: Mapped[str] = mapped_column(String(200), default="")
    result: Mapped[str] = mapped_column(String(32), default="ok")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
