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

from app.models import Binding, PatientProfile, User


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
