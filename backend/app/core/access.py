"""健康资料访问的统一判定（M7.2.7）。

原则：
- 本人/建档人直接放行；
- 家庭授权（FamilyAuthorization）只有在**绑定仍有效**时才可用于读取健康资料；
- 绑定按双向匹配（谁发起都算同一组关系）；
- 管理员不参与这里的判定，也不获得健康资料读取能力。
"""

from __future__ import annotations

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.responses import ApiError
from app.core.security import utcnow
from app.models import Binding, FamilyAuthorization, PatientProfile, User
from app.models.patient import AUTH_ACTIVE, PROFILE_ACTIVE


def has_active_binding(db: Session, user_a: str, user_b: str) -> bool:
    """两个账号之间是否存在生效中的家庭绑定（双向）。"""
    if not user_a or not user_b or user_a == user_b:
        return False
    return (
        db.scalar(
            select(Binding.id).where(
                Binding.state == "active",
                or_(
                    and_(Binding.requester_id == user_a, Binding.target_id == user_b),
                    and_(Binding.requester_id == user_b, Binding.target_id == user_a),
                ),
            )
        )
        is not None
    )


def profile_owner_id(profile: PatientProfile) -> str:
    return profile.self_user_id or profile.owner_user_id or ""


def family_records_access(
    db: Session, viewer: User, patient_id: str, code: str
) -> bool:
    """家属通过家庭授权读取健康资料：授权有效 + 绑定仍有效。"""
    from app.core import permissions

    if not patient_id:
        return False
    profile = db.get(PatientProfile, patient_id)
    if profile is None:
        return False
    if profile.self_user_id == viewer.id or profile.owner_user_id == viewer.id:
        return True
    if not permissions.has_permission(db, viewer, patient_id, code):
        return False
    return has_active_binding(db, viewer.id, profile_owner_id(profile))


def ai_profile_access(db: Session, viewer: User, patient_id: str) -> bool:
    """AI 健康上下文访问权（M7.2.8-B）。

    与 `family_records_access` / `permissions.active_codes` 刻意解耦：
    - 患者本人（`self_user_id == viewer.id`）直接放行；
    - 代建 owner（`self_user_id is None`，`owner_user_id == viewer.id`）**不自动放行**；
    - 家属/其他：必须有独立的 `FAMILY_AI_PROFILE_READ` 授权（未过期）+ 双向家庭绑定。

    不调用 `active_codes`，避免 owner 自动获得全量权限码而误放行。
    """
    from app.core import permissions

    if not patient_id:
        return False
    profile = db.get(PatientProfile, patient_id)
    if profile is None or profile.status != PROFILE_ACTIVE:
        return False
    if profile.self_user_id == viewer.id:
        return True
    # 家属/其他：显式 AI 授权 + 未过期 + 有效绑定
    auth = db.scalar(
        select(FamilyAuthorization.id).where(
            FamilyAuthorization.patient_id == patient_id,
            FamilyAuthorization.grantee_user_id == viewer.id,
            FamilyAuthorization.permission_code == permissions.AI_PROFILE_READ,
            FamilyAuthorization.status == AUTH_ACTIVE,
            or_(
                FamilyAuthorization.expires_at.is_(None),
                FamilyAuthorization.expires_at > utcnow(),
            ),
        )
    )
    if auth is None:
        return False
    return has_active_binding(db, viewer.id, profile_owner_id(profile))


def require_ai_profile_read(
    db: Session, viewer: User, patient_id: str, message: str = "缺少 AI 健康资料授权"
) -> None:
    """不满足 AI 健康上下文访问权时抛 403。"""
    if not ai_profile_access(db, viewer, patient_id):
        raise ApiError(403, message)
