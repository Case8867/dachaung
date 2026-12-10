"""患者数据权限码与校验（手册 §3.2）。

家庭关系本身不授予访问权：一切以 `FamilyAuthorization` 的具体权限码为准。
本人档案（`self_user_id` 指向当前账号）默认拥有全部权限。
"""

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.responses import ApiError
from app.core.security import utcnow
from app.models import FamilyAuthorization, PatientProfile, User
from app.models.patient import AUTH_ACTIVE

HEALTH_VIEW = "FAMILY_HEALTH_VIEW"
DAILY_REPORT = "FAMILY_DAILY_REPORT"
RISK_NOTICE = "FAMILY_RISK_NOTICE"
RECORD_MANAGE = "FAMILY_RECORD_MANAGE"
MEDICATION_MANAGE = "FAMILY_MEDICATION_MANAGE"
ORDER_PAY = "FAMILY_ORDER_PAY"
ORDER_CREATE = "FAMILY_ORDER_CREATE"
AI_PROFILE_READ = "FAMILY_AI_PROFILE_READ"

PERMISSION_CODES = (
    HEALTH_VIEW,
    DAILY_REPORT,
    RISK_NOTICE,
    RECORD_MANAGE,
    MEDICATION_MANAGE,
    ORDER_PAY,
    ORDER_CREATE,
    AI_PROFILE_READ,
)

# 接受家庭绑定后自动授予的最小权限：只允许代为预约，不含健康数据
DEFAULT_ON_BINDING = (ORDER_CREATE,)

CODE_LABELS = {
    HEALTH_VIEW: "健康信息查看",
    DAILY_REPORT: "健康日报订阅",
    RISK_NOTICE: "风险通知",
    RECORD_MANAGE: "健康档案管理",
    MEDICATION_MANAGE: "用药计划管理",
    ORDER_PAY: "订单费用代付",
    ORDER_CREATE: "代为预约",
    AI_PROFILE_READ: "AI 持续档案访问",
}


def active_codes(db: Session, viewer: User, patient_id: str) -> set[str]:
    """当前账号在该就诊人上的有效权限码集合。

    本人档案与本人代建的档案（`owner_user_id`）默认拥有全部权限；
    其他账号必须持有对应的 `FamilyAuthorization`。
    """
    if not patient_id:
        return set()
    profile = db.get(PatientProfile, patient_id)
    if profile and (profile.self_user_id == viewer.id or profile.owner_user_id == viewer.id):
        return set(PERMISSION_CODES)
    rows = db.scalars(
        select(FamilyAuthorization.permission_code).where(
            FamilyAuthorization.grantee_user_id == viewer.id,
            FamilyAuthorization.patient_id == patient_id,
            FamilyAuthorization.status == AUTH_ACTIVE,
            or_(
                FamilyAuthorization.expires_at.is_(None),
                FamilyAuthorization.expires_at > utcnow(),
            ),
        )
    ).all()
    return set(rows)


def has_permission(db: Session, viewer: User, patient_id: str, code: str) -> bool:
    return code in active_codes(db, viewer, patient_id)


def require_permission(
    db: Session,
    viewer: User,
    patient_id: str,
    code: str,
    message: str = "无权访问该就诊人信息",
) -> None:
    if not has_permission(db, viewer, patient_id, code):
        raise ApiError(403, message)
