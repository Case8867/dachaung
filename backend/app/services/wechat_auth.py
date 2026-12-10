import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.responses import ApiError
from app.core.security import digest_token, new_token, utcnow
from app.models import Session as UserSession
from app.models import User
from app.schemas.auth import LoginSession, LoginUser
from datetime import timedelta

MOCK_ROLES = {"mock-guide": "guide"}
GUIDE_IDS = {"guide": "guide_001"}
MOCK_NAMES = {"guide": "周师傅"}

# 调试阶段：无微信凭证时用本地稳定设备标识模拟 openid，走静默游客登录
DEVICE_PREFIX = "device:"


def _issue_session(db: Session, user: User) -> LoginSession:
    """签发会话，返回与手机号登录一致的契约（含 maskedPhone/phoneVerified）。"""
    token = new_token()
    settings = get_settings()
    session = UserSession(
        token_digest=digest_token(token),
        user_id=user.id,
        expires_at=utcnow() + timedelta(seconds=settings.session_ttl_seconds),
    )
    db.add(session)
    db.commit()
    return LoginSession(
        token=token,
        role="guide" if user.role == "guide" else "user",
        user=LoginUser(
            id=user.id,
            name=user.name,
            masked_phone=user.masked_phone,
            phone_verified=bool(user.phone_verified),
        ),
    )


def _resolve_openid(code: str) -> str:
    settings = get_settings()
    if not settings.wechat_app_id or not settings.wechat_app_secret:
        raise ApiError(503, "微信登录未配置")
    try:
        with httpx.Client(timeout=5.0) as client:
            response = client.get(
                "https://api.weixin.qq.com/sns/jscode2session",
                params={
                    "appid": settings.wechat_app_id,
                    "secret": settings.wechat_app_secret,
                    "js_code": code,
                    "grant_type": "authorization_code",
                },
            )
            data = response.json()
            openid = data.get("openid")
            if not openid:
                raise RuntimeError("微信未返回 openid")
            return "wx:" + openid
    except Exception as exc:
        raise ApiError(502, "微信登录服务调用失败") from exc


def wechat_login(db: Session, code: str) -> LoginSession:
    """微信登录。

    - 正式 code：code2Session 换 openid，老用户识别 / 新用户建游客账号。
    - 调试 device:xxx：无微信凭证时用本地稳定标识模拟 openid，支持静默登录。
    - mock-guide：本地演示陪诊师账号（角色统一为 user/guide 两种）。
    """
    code = (code or "").strip()
    if not code or len(code) > 256:
        raise ApiError(422, "登录凭据无效")

    if code in MOCK_ROLES or code.startswith(DEVICE_PREFIX):
        settings = get_settings()
        # 调试身份只在开发/测试环境、且显式开启开关时可用；生产一律拒绝。
        if settings.app_env == "production" or not settings.debug_login_enabled:
            raise ApiError(403, "调试登录未开启")
        if code in MOCK_ROLES:
            role = MOCK_ROLES[code]
            openid = "mock:" + role
        else:
            # 以设备标识作为稳定 openid，建立普通用户游客账号（角色固定为 user）
            device_id = code[len(DEVICE_PREFIX):].strip()
            if not device_id:
                raise ApiError(422, "设备标识无效")
            openid = "device:" + device_id
            role = "user"
    else:
        openid = _resolve_openid(code)
        role = "user"

    user = db.scalar(select(User).where(User.openid == openid))
    if not user:
        user = User(
            id="usr_" + openid.replace(":", "_")[-24:],
            openid=openid,
            name=MOCK_NAMES.get(role, "微信用户"),
            role=role,
            guide_id=GUIDE_IDS.get(role, ""),
            review_status="approved" if role == "guide" else "",
            gender="",
            avatar="",
            phone_verified=False,
        )
        db.add(user)
        db.flush()
    return _issue_session(db, user)


def logout(db: Session, token: str) -> dict:
    from app.services.auth import logout as auth_logout
    return auth_logout(db, token).model_dump(by_alias=True)


def get_me(user: User) -> dict:
    return {
        "id": user.id,
        "name": user.name,
        "gender": user.gender,
        "avatar": user.avatar,
        "role": user.role,
        # 平台员工岗位（空字符串表示非员工），供管理端路由守卫使用
        "staffRole": getattr(user, "staff_role", "") or "",
    }


def update_me(db: Session, user: User, data: dict) -> dict:
    if "name" in data:
        name = str(data["name"]).strip()
        if not name or len(name) > 32:
            raise ApiError(422, "姓名无效")
        user.name = name
    if "gender" in data:
        user.gender = str(data["gender"])[:8]
    if "avatar" in data:
        user.avatar = str(data["avatar"])[:255]
    db.commit()
    return get_me(user)
