import logging
import secrets
from datetime import timedelta

import httpx
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.responses import ApiError
from app.core.security import (
    codes_match,
    digest_token,
    hash_password,
    make_challenge_code,
    mask_phone,
    new_id,
    new_request_id,
    new_token,
    normalize_cn_phone,
    phone_lookup_key,
    utcnow,
    validate_password_format,
    verify_password,
)
from app.models import AuthAttempt, PasswordCredential, Session as UserSession, SmsChallenge, User
from app.schemas.auth import (
    LoginSession,
    LoginUser,
    OkResponse,
    RegisterResponse,
    SmsCodeResponse,
    WechatPhoneResponse,
)

logger = logging.getLogger(__name__)


def record_attempt(db: Session, key: str, kind: str, success: bool) -> None:
    db.add(AuthAttempt(key_col=key, kind=kind, success=success))


def check_failure_limit(db: Session, key: str, kind: str, settings: Settings) -> None:
    since = utcnow() - timedelta(seconds=settings.auth_failure_window_seconds)
    failures = db.scalar(
        select(func.count(AuthAttempt.id))
        .where(AuthAttempt.key_col == key, AuthAttempt.kind == kind, AuthAttempt.success.is_(False))
        .where(AuthAttempt.created_at >= since)
    )
    if failures and failures >= settings.auth_failure_phone_limit:
        raise ApiError(429, "尝试次数过多，请稍后再试")


def check_ip_failure_limit(db: Session, ip: str, kind: str, settings: Settings) -> None:
    since = utcnow() - timedelta(seconds=settings.auth_failure_window_seconds)
    count = db.scalar(
        select(func.count(AuthAttempt.id))
        .where(AuthAttempt.key_col == ip, AuthAttempt.kind == kind, AuthAttempt.success.is_(False))
        .where(AuthAttempt.created_at >= since)
    )
    if count and count >= settings.auth_failure_ip_limit:
        raise ApiError(429, "尝试次数过多，请稍后再试")


def send_sms_code(db: Session, phone: str, role: str, purpose: str, ip: str, provider) -> SmsCodeResponse:
    settings = get_settings()
    try:
        normalized = normalize_cn_phone(phone)
    except ValueError as exc:
        raise ApiError(422, str(exc)) from exc
    phone_key = phone_lookup_key(normalized, settings.phone_lookup_secret)
    now = utcnow()

    recent = db.scalar(
        select(SmsChallenge)
        .where(
            SmsChallenge.phone_hmac == phone_key,
            SmsChallenge.role == role,
            SmsChallenge.purpose == purpose,
            SmsChallenge.created_at >= now - timedelta(seconds=settings.sms_resend_seconds),
        )
        .order_by(SmsChallenge.created_at.desc())
        .limit(1)
    )
    if recent:
        raise ApiError(429, "验证码发送过于频繁，请稍后再试")

    hourly = db.scalar(
        select(func.count(SmsChallenge.request_id)).where(
            SmsChallenge.phone_hmac == phone_key,
            SmsChallenge.created_at >= now - timedelta(hours=1),
        )
    )
    daily = db.scalar(
        select(func.count(SmsChallenge.request_id)).where(
            SmsChallenge.phone_hmac == phone_key,
            SmsChallenge.created_at >= now - timedelta(hours=24),
        )
    )
    ip_hourly = db.scalar(
        select(func.count(SmsChallenge.request_id)).where(
            SmsChallenge.request_ip == ip,
            SmsChallenge.created_at >= now - timedelta(hours=1),
        )
    )
    if (hourly or 0) >= settings.sms_hourly_limit or (daily or 0) >= settings.sms_daily_limit:
        raise ApiError(429, "验证码发送次数过多，请稍后再试")
    if (ip_hourly or 0) >= settings.sms_ip_hourly_limit:
        raise ApiError(429, "请求过于频繁，请稍后再试")

    code = f"{secrets.randbelow(1_000_000):06d}"
    try:
        provider.send(normalized, code, purpose)
    except RuntimeError as exc:
        raise ApiError(503, "短信服务暂不可用") from exc
    except Exception as exc:
        logger.exception("sms provider failed")
        raise ApiError(502, "短信服务调用失败") from exc

    request_id = new_request_id()
    challenge = SmsChallenge(
        request_id=request_id,
        phone_hmac=phone_key,
        role=role,
        purpose=purpose,
        code_hmac=make_challenge_code(settings.challenge_secret, request_id, phone_key, code),
        expires_at=now + timedelta(seconds=settings.sms_ttl_seconds),
        request_ip=ip,
    )
    db.add(challenge)
    db.commit()
    return SmsCodeResponse(
        requestId=request_id,
        resendAfter=settings.sms_resend_seconds,
        expiresIn=settings.sms_ttl_seconds,
    )


def verify_challenge(
    db: Session,
    request_id: str,
    phone_key: str,
    role: str,
    purpose: str,
    code: str,
    settings: Settings,
    kind: str,
) -> SmsChallenge:
    challenge = db.get(SmsChallenge, request_id)
    now = utcnow()
    if not challenge:
        raise ApiError(422, "验证码挑战无效")
    if challenge.used_at is not None:
        raise ApiError(422, "验证码已使用")
    if challenge.expires_at <= now:
        raise ApiError(422, "验证码已过期")
    if challenge.phone_hmac != phone_key or challenge.role != role or challenge.purpose != purpose:
        raise ApiError(422, "验证码与手机号、身份或用途不匹配")
    if challenge.attempts >= settings.sms_max_attempts:
        raise ApiError(429, "验证码尝试次数过多，请重新获取")

    expected = make_challenge_code(settings.challenge_secret, request_id, phone_key, code)
    if not codes_match(expected, challenge.code_hmac):
        challenge.attempts += 1
        record_attempt(db, phone_key, kind, False)
        db.commit()
        raise ApiError(401, "验证码不正确")

    return challenge


def find_user_by_phone(db: Session, phone_key: str) -> User | None:
    return db.scalar(select(User).where(User.phone_hmac == phone_key))


def build_session(user: User, settings: Settings) -> tuple[str, UserSession]:
    token = new_token()
    now = utcnow()
    session = UserSession(
        token_digest=digest_token(token),
        user_id=user.id,
        created_at=now,
        expires_at=now + timedelta(seconds=settings.session_ttl_seconds),
    )
    return token, session


def build_login_session(user: User, token: str) -> LoginSession:
    return LoginSession(
        token=token,
        role=user.role,
        user=LoginUser(
            id=user.id,
            name=user.name,
            maskedPhone=user.masked_phone,
            phoneVerified=user.phone_verified,
        ),
    )


def register(db: Session, phone: str, role: str, code: str, request_id: str, password: str, ip: str) -> RegisterResponse:
    settings = get_settings()
    try:
        normalized = normalize_cn_phone(phone)
    except ValueError as exc:
        raise ApiError(422, str(exc)) from exc
    if not validate_password_format(password):
        raise ApiError(422, "密码须为 8 至 32 位且不含空白字符")

    phone_key = phone_lookup_key(normalized, settings.phone_lookup_secret)
    check_failure_limit(db, phone_key, "register", settings)
    check_ip_failure_limit(db, ip, "register", settings)
    challenge = verify_challenge(db, request_id, phone_key, role, "register", code, settings, "register")

    if find_user_by_phone(db, phone_key):
        raise ApiError(409, "手机号已注册")

    now = utcnow()
    user = User(
        id=new_id("usr"),
        name="用户" + normalized[-4:],
        role=role,
        phone_hmac=phone_key,
        phone_number=normalized,
        masked_phone=mask_phone(normalized),
        phone_verified=True,
        verified_at=now,
        review_status="pending" if role == "guide" else "",
    )
    credential = PasswordCredential(user_id=user.id, password_hash=hash_password(password))
    db.add(user)
    db.add(credential)
    challenge.used_at = now
    record_attempt(db, phone_key, "register", True)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(409, "手机号已注册") from exc
    return RegisterResponse(registered=True, role=user.role, reviewStatus=user.review_status)


def login(
    db: Session,
    phone: str,
    role: str,
    method: str,
    password: str | None,
    code: str | None,
    request_id: str | None,
    ip: str,
) -> LoginSession:
    settings = get_settings()
    try:
        normalized = normalize_cn_phone(phone)
    except ValueError as exc:
        raise ApiError(422, str(exc)) from exc
    phone_key = phone_lookup_key(normalized, settings.phone_lookup_secret)

    check_failure_limit(db, phone_key, "login", settings)
    check_ip_failure_limit(db, ip, "login", settings)

    user = find_user_by_phone(db, phone_key)
    if not user:
        raise ApiError(404, "账号不存在，请先注册")
    if user.role != role:
        raise ApiError(403, "身份不符，请切换登录身份")
    if user.disabled:
        raise ApiError(403, "账号不可用")
    if role == "guide" and user.review_status != "approved":
        raise ApiError(403, "陪诊师账号待审核或审核未通过")

    if method == "password":
        credential = db.get(PasswordCredential, user.id)
        if not credential or not password or not verify_password(password, credential.password_hash):
            record_attempt(db, phone_key, "login", False)
            db.commit()
            raise ApiError(401, "手机号或密码不正确")
    else:
        challenge = verify_challenge(db, request_id or "", phone_key, role, "login", code or "", settings, "login")
        challenge.used_at = utcnow()

    token, session = build_session(user, settings)
    db.add(session)
    record_attempt(db, phone_key, "login", True)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        logger.exception("session create failed")
        raise ApiError(500, "登录失败，请重试") from exc
    return build_login_session(user, token)


def reset_password(
    db: Session, phone: str, role: str, code: str, request_id: str, password: str, ip: str
) -> OkResponse:
    settings = get_settings()
    try:
        normalized = normalize_cn_phone(phone)
    except ValueError as exc:
        raise ApiError(422, str(exc)) from exc
    if not validate_password_format(password):
        raise ApiError(422, "密码须为 8 至 32 位且不含空白字符")

    phone_key = phone_lookup_key(normalized, settings.phone_lookup_secret)
    check_failure_limit(db, phone_key, "reset", settings)
    check_ip_failure_limit(db, ip, "reset", settings)
    challenge = verify_challenge(db, request_id, phone_key, role, "reset", code, settings, "reset")

    user = find_user_by_phone(db, phone_key)
    if not user:
        raise ApiError(404, "账号不存在，请先注册")
    if user.role != role:
        raise ApiError(403, "身份不符，请切换登录身份")

    now = utcnow()
    credential = db.get(PasswordCredential, user.id)
    if credential:
        credential.password_hash = hash_password(password)
        credential.updated_at = now
    else:
        db.add(PasswordCredential(user_id=user.id, password_hash=hash_password(password)))
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    challenge.used_at = now
    record_attempt(db, phone_key, "reset", True)
    db.commit()
    return OkResponse(ok=True)


def logout(db: Session, token: str) -> OkResponse:
    digest = digest_token(token)
    session = db.get(UserSession, digest)
    if not session or session.revoked_at is not None or session.expires_at <= utcnow():
        raise ApiError(401, "会话已失效")
    session.revoked_at = utcnow()
    db.commit()
    return OkResponse(ok=True)


def current_user(db: Session, token: str) -> User:
    session = db.get(UserSession, digest_token(token))
    if not session or session.revoked_at is not None or session.expires_at <= utcnow():
        raise ApiError(401, "未登录或会话已失效")
    user = db.get(User, session.user_id)
    if not user or user.disabled:
        raise ApiError(401, "未登录或会话已失效")
    return user


def bind_wechat_phone(db: Session, user: User, code: str) -> WechatPhoneResponse:
    settings = get_settings()
    if not settings.wechat_app_id or not settings.wechat_app_secret:
        raise ApiError(503, "手机号服务未配置")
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
            token_data = token_response.json()
            access_token = token_data.get("access_token")
            if not access_token:
                raise RuntimeError("access_token 获取失败")
            phone_response = client.post(
                "https://api.weixin.qq.com/wxa/business/getuserphonenumber",
                params={"access_token": access_token},
                json={"code": code},
            )
            phone_data = phone_response.json()
            if phone_data.get("errcode") not in (0, None):
                raise RuntimeError("手机号凭据无效")
            info = phone_data.get("phone_info") or {}
    except Exception as exc:
        logger.exception("wechat phone service failed")
        raise ApiError(502, "微信手机号服务调用失败") from exc

    pure = str(info.get("purePhoneNumber") or "")
    country = str(info.get("countryCode") or "86")
    if not pure:
        raise ApiError(502, "微信未返回有效手机号")
    normalized = f"+{country}{pure}" if country and not pure.startswith("+") else pure
    try:
        normalized = normalize_cn_phone(normalized)
    except ValueError as exc:
        raise ApiError(422, "手机号格式无效") from exc

    phone_key = phone_lookup_key(normalized, settings.phone_lookup_secret)
    owner = find_user_by_phone(db, phone_key)
    if owner and owner.id != user.id:
        raise ApiError(409, "手机号已关联其他账号")

    now = utcnow()
    user.phone_hmac = phone_key
    user.phone_number = normalized
    user.masked_phone = mask_phone(normalized)
    user.phone_verified = True
    user.verified_at = now
    db.commit()
    return WechatPhoneResponse(verified=True, maskedPhone=user.masked_phone)
