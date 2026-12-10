"""审计写入（手册 §22.4、§23.1）。"""

from sqlalchemy.orm import Session

from app.core.security import new_id
from app.models import AuditLog, User


def write_audit(
    db: Session,
    actor: User | None,
    action: str,
    resource_type: str = "",
    resource_id: str = "",
    purpose: str = "",
    result: str = "ok",
    detail: dict | None = None,
) -> AuditLog:
    log = AuditLog(
        id=new_id("audit"),
        actor_id=actor.id if actor else "",
        actor_role=(getattr(actor, "staff_role", "") or (actor.role if actor else "")),
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        purpose=purpose[:200],
        result=result,
        detail=detail or {},
    )
    db.add(log)
    return log
