import base64
import io
import re
import secrets
from datetime import datetime, timedelta, timezone

import httpx
import segno
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.responses import ApiError
from app.core.security import (
    make_invite_digest,
    new_id,
    phone_lookup_key,
    utcnow,
)
from app.models import AuthAttempt, Binding, BindingInvite, User

_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,32}$")
_INVITE_TTL = timedelta(minutes=15)
_WINDOW = timedelta(seconds=60)


def normalize_lookup_phone(raw: str) -> str:
    value = (raw or "").strip().replace(" ", "").replace("-", "")
    if re.fullmatch(r"1[3-9]\d{9}", value):
        return "+86" + value
    if value.startswith("+"):
        digits = value[1:]
        if digits.isdigit() and 8 <= len(digits) <= 15:
            return "+" + digits
    raise ValueError("手机号格式无效")


def _rate_limit(db: Session, user_id: str, kind: str, limit: int) -> None:
    db.add(AuthAttempt(key_col=user_id, kind=kind, success=True))
    db.commit()
    count = db.scalar(
        select(func.count(AuthAttempt.id)).where(
            AuthAttempt.key_col == user_id,
            AuthAttempt.kind == kind,
            AuthAttempt.created_at >= utcnow() - _WINDOW,
        )
    )
    if count and count > limit:
        raise ApiError(429, "请求过于频繁，请稍后再试")


def lookup_phone(db: Session, viewer: User, phone: str) -> dict:
    if viewer.role != "user":
        raise ApiError(403, "仅普通用户可查找绑定账号")
    _rate_limit(db, viewer.id, "binding_lookup", 10)
    try:
        normalized = normalize_lookup_phone(phone)
    except ValueError as exc:
        raise ApiError(422, str(exc)) from exc
    settings = get_settings()
    key = phone_lookup_key(normalized, settings.phone_lookup_secret)
    target = db.scalar(
        select(User).where(
            User.phone_hmac == key,
            User.phone_verified.is_(True),
            User.role == "user",
        )
    )
    if not target or target.id == viewer.id:
        raise ApiError(404, "未找到可绑定的账号")
    return {"id": target.id, "name": target.name}


def list_bindings(db: Session, viewer: User) -> dict:
    if viewer.role != "user":
        raise ApiError(403, "仅普通用户可查看绑定")
    rows = db.scalars(
        select(Binding).where(
            (Binding.requester_id == viewer.id) | (Binding.target_id == viewer.id)
        )
    ).all()
    result: dict[str, list] = {"incoming": [], "outgoing": []}
    for row in rows:
        outgoing = row.requester_id == viewer.id
        other_id = row.target_id if outgoing else row.requester_id
        other = db.get(User, other_id)
        result["outgoing" if outgoing else "incoming"].append(
            {
                "id": row.id,
                "direction": "outgoing" if outgoing else "incoming",
                "userId": other_id,
                "name": other.name if other else "",
                "state": row.state,
                "createdAt": _beijing_second(row.created_at),
                "updatedAt": _beijing_second(row.updated_at),
            }
        )
    return result


def _beijing_second(value: datetime) -> str:
    from app.core.security import beijing_string

    return beijing_string(value, with_seconds=True)


def create_binding(db: Session, viewer: User, target_id: str) -> dict:
    if viewer.role != "user":
        raise ApiError(403, "仅普通用户可发起绑定")
    _rate_limit(db, viewer.id, "binding_create", 10)
    target = db.get(User, target_id)
    if not target or target.role != "user":
        raise ApiError(404, "目标账号不存在")
    if target.id == viewer.id:
        raise ApiError(422, "不能与自己绑定")

    existing = db.scalar(
        select(Binding).where(
            Binding.requester_id == viewer.id, Binding.target_id == target.id
        )
    )
    if existing and existing.state in ("pending", "active"):
        raise ApiError(409, "已存在待确认或有效绑定")
    if existing:
        existing.state = "pending"
        existing.updated_at = utcnow()
        binding = existing
    else:
        binding = Binding(
            id=new_id("binding"), requester_id=viewer.id, target_id=target.id, state="pending"
        )
        db.add(binding)
    db.commit()
    return {
        "id": binding.id,
        "direction": "outgoing",
        "userId": target.id,
        "name": target.name,
        "state": binding.state,
        "createdAt": _beijing_second(binding.created_at),
        "updatedAt": _beijing_second(binding.updated_at),
    }


def _change_state(db: Session, viewer: User, binding_id: str, action: str) -> dict:
    if viewer.role != "user":
        raise ApiError(403, "仅普通用户可处理绑定")
    binding = db.get(Binding, binding_id)
    if not binding:
        raise ApiError(404, "绑定记录不存在")

    if action == "accept":
        if binding.target_id != viewer.id or binding.state != "pending":
            raise ApiError(409, "当前绑定不可同意")
        binding.state = "active"
        other_id = binding.requester_id
    elif action == "reject":
        if binding.target_id != viewer.id or binding.state != "pending":
            raise ApiError(409, "当前绑定不可拒绝")
        binding.state = "rejected"
        other_id = binding.requester_id
    else:
        if viewer.id not in (binding.requester_id, binding.target_id):
            raise ApiError(403, "不是绑定参与方")
        if binding.state == "pending" and binding.requester_id != viewer.id:
            raise ApiError(409, "待确认请求只能由发起方撤回")
        if binding.state == "revoked":
            # 幂等：重复解绑返回当前已解除状态，不重复撤销/审计
            other_id = (
                binding.target_id
                if binding.requester_id == viewer.id
                else binding.requester_id
            )
            other = db.get(User, other_id)
            return {
                "id": binding.id,
                "direction": "outgoing" if binding.requester_id == viewer.id else "incoming",
                "userId": other_id,
                "name": other.name if other else "",
                "state": binding.state,
                "createdAt": _beijing_second(binding.created_at),
                "updatedAt": _beijing_second(binding.updated_at),
            }
        if binding.state not in ("pending", "active"):
            raise ApiError(409, "当前绑定不可解除")
        binding.state = "revoked"
        other_id = binding.target_id if binding.requester_id == viewer.id else binding.requester_id

    binding.updated_at = utcnow()
    if action == "revoke":
        from app.core.audit import write_audit

        write_audit(
            db,
            viewer,
            "binding.revoke",
            "binding",
            binding.id,
            purpose="解除家庭绑定",
            detail={"otherUserId": other_id},
        )
    db.commit()
    other = db.get(User, other_id)
    _sync_authorization(db, binding, viewer, other, action)
    return {
        "id": binding.id,
        "direction": "outgoing" if binding.requester_id == viewer.id else "incoming",
        "userId": other_id,
        "name": other.name if other else "",
        "state": binding.state,
        "createdAt": _beijing_second(binding.created_at),
        "updatedAt": _beijing_second(binding.updated_at),
    }


def _sync_authorization(
    db: Session, binding: Binding, actor: User, other: User | None, action: str
) -> None:
    """绑定生效/解除时同步"代为预约"授权（不含健康数据）。"""
    from app.services.patients import (
        ensure_binding_authorization,
        revoke_binding_authorization,
    )

    if not other:
        return
    if action == "accept" and binding.state == "active":
        # 目标方同意后，请求方获得"为对方代预约"的权限
        ensure_binding_authorization(db, owner=actor, grantee=other)
    elif action == "revoke" and binding.state == "revoked":
        owner = db.get(User, binding.target_id)
        grantee = db.get(User, binding.requester_id)
        if owner and grantee:
            revoke_binding_authorization(db, owner=owner, grantee=grantee, actor=actor)


def accept_binding(db: Session, viewer: User, binding_id: str) -> dict:
    return _change_state(db, viewer, binding_id, "accept")


def reject_binding(db: Session, viewer: User, binding_id: str) -> dict:
    return _change_state(db, viewer, binding_id, "reject")


def revoke_binding(db: Session, viewer: User, binding_id: str) -> dict:
    return _change_state(db, viewer, binding_id, "revoke")


def _qr_base64(payload: str) -> str:
    qr = segno.make(payload, error="m")
    buffer = io.BytesIO()
    qr.save(buffer, kind="png", scale=6, border=2)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def create_invite(db: Session, viewer: User) -> dict:
    if viewer.role != "user":
        raise ApiError(403, "仅普通用户可生成邀请")
    _rate_limit(db, viewer.id, "binding_invite", 5)
    settings = get_settings()
    token = secrets.token_urlsafe(16)
    digest = make_invite_digest(settings.phone_lookup_secret, token)
    invite = BindingInvite(
        id=new_id("invite"),
        token_digest=digest,
        owner_id=viewer.id,
        expires_at=utcnow() + _INVITE_TTL,
    )
    db.add(invite)

    payload = f"pages/family/index?scene={token}"
    if settings.wechat_app_id and settings.wechat_app_secret:
        try:
            with httpx.Client(timeout=5.0) as client:
                token_response = client.get(
                    "https://api.weixin.qq.com/cgi-bin/token",
                    params={
                        "grant_type": "client_credential",
                        "appid": settings.wechat_app_id,
                        "secret": settings.wechat_app_secret,
                    },
                )
                access_token = token_response.json().get("access_token")
                if not access_token:
                    raise RuntimeError("access_token 获取失败")
                code_response = client.post(
                    "https://api.weixin.qq.com/wxa/getwxacodeunlimit",
                    params={"access_token": access_token},
                    json={"scene": token, "page": "pages/family/index", "check_path": False},
                )
                data = code_response.json() if "json" in code_response.headers.get("content-type", "") else None
                if data and data.get("errcode"):
                    raise RuntimeError("小程序码生成失败")
                qr = base64.b64encode(code_response.content).decode("ascii")
        except Exception as exc:
            raise ApiError(502, "小程序码生成失败") from exc
    else:
        qr = _qr_base64(payload)

    db.commit()
    expires_at = (datetime.now(timezone.utc) + _INVITE_TTL).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return {"token": token, "qrBase64": qr, "expiresAt": expires_at}


def redeem_invite(db: Session, viewer: User, token: str) -> dict:
    if viewer.role != "user":
        raise ApiError(403, "仅普通用户可消费邀请")
    _rate_limit(db, viewer.id, "binding_redeem", 20)
    if not _TOKEN_PATTERN.fullmatch(token or ""):
        raise ApiError(422, "邀请码格式无效")
    settings = get_settings()
    digest = make_invite_digest(settings.phone_lookup_secret, token)
    invite = db.scalar(select(BindingInvite).where(BindingInvite.token_digest == digest))
    if not invite or invite.used_at is not None or invite.expires_at <= utcnow():
        raise ApiError(410, "邀请码已失效或已使用")
    owner = db.get(User, invite.owner_id)
    if not owner or owner.id == viewer.id:
        raise ApiError(410, "邀请码不可用于本人")
    invite.used_at = utcnow()
    db.commit()
    return {"id": owner.id, "name": owner.name}
