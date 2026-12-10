"""就诊人档案与家庭授权（手册 §3.2、§3.4）。"""

import secrets

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core import permissions
from app.core.audit import write_audit
from app.core.responses import ApiError
from app.core.security import utcnow
from app.core.timeutil import parse_expiry, parse_local_date
from app.models import FamilyAuthorization, PatientProfile, RecordGrant, User
from app.models.patient import AUTH_ACTIVE, AUTH_REVOKED, PROFILE_ACTIVE

MAX_PROFILES_PER_OWNER = 10


def self_profile_id(user_id: str) -> str:
    return "patient_" + user_id


def ensure_self_profile(db: Session, viewer: User) -> PatientProfile:
    """本人档案：首次访问时创建，后续直接复用。"""
    profile = db.scalar(
        select(PatientProfile).where(PatientProfile.self_user_id == viewer.id)
    )
    if profile is not None:
        return profile
    profile = PatientProfile(
        id=self_profile_id(viewer.id),
        owner_user_id=viewer.id,
        self_user_id=viewer.id,
        display_name=viewer.name or "本人",
        relation_to_owner="self",
        gender=viewer.gender or "",
        status=PROFILE_ACTIVE,
    )
    db.add(profile)
    db.commit()
    return profile


def resolve_patient(db: Session, viewer: User, patient_ref: str) -> PatientProfile:
    """把请求里的 patientId 解析成档案：支持 `self`、档案 ID、以及历史 user ID。"""
    reference = (patient_ref or "").strip()
    if reference in ("", "self", viewer.id):
        return ensure_self_profile(db, viewer)
    profile = db.get(PatientProfile, reference)
    if profile is None:
        profile = db.scalar(
            select(PatientProfile).where(PatientProfile.self_user_id == reference)
        )
    if profile is None:
        raise ApiError(403, "服务对象未授权")
    return profile


def require_patient(
    db: Session, viewer: User, patient_ref: str, code: str, message: str = "服务对象未授权"
) -> PatientProfile:
    profile = resolve_patient(db, viewer, patient_ref)
    if profile.status != PROFILE_ACTIVE:
        raise ApiError(409, "该就诊人档案待确认，暂不可使用")
    if not permissions.has_permission(db, viewer, profile.id, code):
        raise ApiError(403, message)
    return profile


def serialize_profile(db: Session, viewer: User, profile: PatientProfile) -> dict:
    return {
        "id": profile.id,
        "name": profile.display_name,
        "relation": profile.relation_to_owner,
        "gender": profile.gender,
        "birthday": profile.birthday.isoformat() if profile.birthday else None,
        "status": profile.status,
        "isSelf": profile.self_user_id == viewer.id,
        "owned": profile.owner_user_id == viewer.id,
        "permissions": sorted(permissions.active_codes(db, viewer, profile.id)),
    }


def list_accessible_patients(db: Session, viewer: User) -> list[dict]:
    ensure_self_profile(db, viewer)
    authorized_ids = db.scalars(
        select(FamilyAuthorization.patient_id).where(
            FamilyAuthorization.grantee_user_id == viewer.id,
            FamilyAuthorization.status == AUTH_ACTIVE,
            # 过期授权不得作为当前有效授权展示（访问时 active_codes 仍会再校验）
            or_(
                FamilyAuthorization.expires_at.is_(None),
                FamilyAuthorization.expires_at > utcnow(),
            ),
        )
    ).all()
    stmt = select(PatientProfile).where(
        PatientProfile.status == PROFILE_ACTIVE,
        (PatientProfile.self_user_id == viewer.id)
        | (PatientProfile.owner_user_id == viewer.id)
        | (PatientProfile.id.in_(authorized_ids)),
    )
    rows = list(db.scalars(stmt).all())
    # 本人档案排在最前，其余按建档时间稳定排序
    rows.sort(key=lambda profile: (profile.self_user_id != viewer.id, profile.created_at, profile.id))
    return [serialize_profile(db, viewer, profile) for profile in rows]


def get_profile(db: Session, viewer: User, patient_id: str) -> dict:
    profile = require_patient(db, viewer, patient_id, permissions.HEALTH_VIEW)
    return serialize_profile(db, viewer, profile)


def create_profile(db: Session, viewer: User, payload: dict) -> dict:
    name = str(payload.get("displayName") or payload.get("name") or "").strip()
    if not name or len(name) > 64:
        raise ApiError(422, "就诊人姓名无效")
    owned = db.scalars(
        select(PatientProfile).where(PatientProfile.owner_user_id == viewer.id)
    ).all()
    if len(owned) >= MAX_PROFILES_PER_OWNER:
        raise ApiError(409, "建档数量已达上限")
    relation = str(payload.get("relationToOwner") or payload.get("relation") or "family")[:16]
    birthday = payload.get("birthday")
    profile = PatientProfile(
        id="patient_" + secrets.token_hex(9),
        owner_user_id=viewer.id,
        self_user_id=None,
        display_name=name,
        relation_to_owner=relation,
        gender=str(payload.get("gender") or "")[:8],
        birthday=parse_local_date(birthday) if birthday else None,
        status=PROFILE_ACTIVE,
    )
    db.add(profile)
    db.commit()
    return serialize_profile(db, viewer, profile)


def grant(
    db: Session, viewer: User, patient_id: str, payload: dict
) -> dict:
    profile = require_patient(db, viewer, patient_id, permissions.RECORD_MANAGE)
    grantee_id = str(payload.get("granteeUserId") or "").strip()
    code = str(payload.get("permissionCode") or "").strip()
    if code not in permissions.PERMISSION_CODES:
        raise ApiError(422, "权限码无效")
    if not grantee_id:
        raise ApiError(422, "请选择被授权人")
    grantee = db.get(User, grantee_id)
    if not grantee or grantee.role != "user":
        raise ApiError(404, "被授权账号不存在")
    if grantee_id == viewer.id:
        raise ApiError(422, "不能授权给自己")

    existing = db.scalar(
        select(FamilyAuthorization).where(
            FamilyAuthorization.patient_id == profile.id,
            FamilyAuthorization.grantee_user_id == grantee_id,
            FamilyAuthorization.permission_code == code,
        )
    )
    expires_at = payload.get("expiresAt")
    parsed_expiry = parse_expiry(expires_at) if expires_at else None
    if existing is not None:
        existing.status = AUTH_ACTIVE
        existing.revoked_at = None
        existing.expires_at = parsed_expiry
        existing.granted_by_user_id = viewer.id
        existing.granted_at = utcnow()
    else:
        existing = FamilyAuthorization(
            id="auth_" + secrets.token_hex(9),
            patient_id=profile.id,
            grantee_user_id=grantee_id,
            permission_code=code,
            scope_json=payload.get("scope") or {},
            status=AUTH_ACTIVE,
            granted_by_user_id=viewer.id,
            granted_at=utcnow(),
            expires_at=parsed_expiry,
        )
        db.add(existing)
    write_audit(
        db,
        viewer,
        "auth.grant",
        "patient",
        profile.id,
        purpose=code,
        detail={"granteeUserId": grantee_id, "permissionCode": code},
    )
    db.commit()
    return serialize_authorization(existing, grantee, profile)


def serialize_authorization(
    row: FamilyAuthorization, grantee: User | None, patient: PatientProfile | None = None
) -> dict:
    status = row.status
    if status == AUTH_ACTIVE and row.expires_at is not None and row.expires_at <= utcnow():
        status = "expired"
    return {
        "id": row.id,
        "patientId": row.patient_id,
        "patientName": patient.display_name if patient else "",
        "granteeUserId": row.grantee_user_id,
        "granteeName": grantee.name if grantee else "",
        "permissionCode": row.permission_code,
        "permissionLabel": permissions.CODE_LABELS.get(row.permission_code, ""),
        "status": status,
        "rawStatus": row.status,
        "grantedAt": row.granted_at.isoformat() + "Z",
        "expiresAt": row.expires_at.isoformat() + "Z" if row.expires_at else None,
        "revokedAt": row.revoked_at.isoformat() + "Z" if row.revoked_at else None,
    }


def list_authorizations(db: Session, viewer: User, patient_id: str) -> list[dict]:
    profile = require_patient(db, viewer, patient_id, permissions.HEALTH_VIEW)
    rows = db.scalars(
        select(FamilyAuthorization)
        .where(FamilyAuthorization.patient_id == profile.id)
        .order_by(FamilyAuthorization.granted_at.desc())
    ).all()
    result = []
    for row in rows:
        result.append(
            serialize_authorization(row, db.get(User, row.grantee_user_id), profile)
        )
    return result


def revoke(db: Session, viewer: User, patient_id: str, authorization_id: str) -> dict:
    profile = require_patient(db, viewer, patient_id, permissions.RECORD_MANAGE)
    row = db.get(FamilyAuthorization, authorization_id)
    if not row or row.patient_id != profile.id:
        raise ApiError(404, "授权记录不存在")
    row.status = AUTH_REVOKED
    row.revoked_at = utcnow()
    write_audit(
        db,
        viewer,
        "auth.revoke",
        "patient",
        profile.id,
        purpose=row.permission_code,
        detail={"authorizationId": row.id, "granteeUserId": row.grantee_user_id},
    )
    db.commit()
    return {"ok": True}


def ensure_binding_authorization(db: Session, owner: User, grantee: User) -> None:
    """绑定确认后，授予请求方"代为预约"权限（不含健康数据）。"""
    profile = ensure_self_profile(db, owner)
    for code in permissions.DEFAULT_ON_BINDING:
        existing = db.scalar(
            select(FamilyAuthorization).where(
                FamilyAuthorization.patient_id == profile.id,
                FamilyAuthorization.grantee_user_id == grantee.id,
                FamilyAuthorization.permission_code == code,
            )
        )
        if existing is None:
            db.add(
                FamilyAuthorization(
                    id="auth_" + secrets.token_hex(9),
                    patient_id=profile.id,
                    grantee_user_id=grantee.id,
                    permission_code=code,
                    scope_json={},
                    status=AUTH_ACTIVE,
                    granted_by_user_id=owner.id,
                    granted_at=utcnow(),
                )
            )
        else:
            existing.status = AUTH_ACTIVE
            existing.revoked_at = None
    db.commit()


def revoke_binding_authorization(
    db: Session, owner: User, grantee: User, actor: User | None = None
) -> None:
    """解绑时撤销"这组关系"下的全部家庭授权与病历共享。

    只作用于 owner 的本人档案 + 当前 grantee：
    - 不影响该患者对其他家属的授权；
    - 不影响该家属与其他患者的授权；
    - 当前模型的 RecordGrant 均在有效绑定前提下创建，因此同组共享一并失效。
    """
    profile = db.scalar(select(PatientProfile).where(PatientProfile.self_user_id == owner.id))
    if profile is None:
        return
    rows = db.scalars(
        select(FamilyAuthorization).where(
            FamilyAuthorization.patient_id == profile.id,
            FamilyAuthorization.grantee_user_id == grantee.id,
            FamilyAuthorization.status == AUTH_ACTIVE,
        )
    ).all()
    codes: list[str] = []
    for row in rows:
        row.status = AUTH_REVOKED
        row.revoked_at = utcnow()
        codes.append(row.permission_code)
    grants = db.scalars(
        select(RecordGrant).where(
            RecordGrant.owner_id == owner.id,
            RecordGrant.recipient_id == grantee.id,
            RecordGrant.revoked_at.is_(None),
        )
    ).all()
    for grant in grants:
        grant.revoked_at = utcnow()
    write_audit(
        db,
        actor or owner,
        "auth.revoke",
        "patient",
        profile.id,
        purpose="家庭解绑撤销授权",
        detail={
            "granteeUserId": grantee.id,
            "permissionCodes": codes,
            "recordGrantsRevoked": len(grants),
        },
    )
    db.commit()
