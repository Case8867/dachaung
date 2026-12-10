from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import bearer_scheme, client_ip, get_current_user
from app.core.responses import ApiError, ok
from app.models import User
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    SmsCodeRequest,
    WechatPhoneRequest,
)
from app.services.auth import (
    bind_wechat_phone,
    login,
    logout,
    register,
    reset_password,
    send_sms_code,
)
from app.services.sms import get_sms_provider

router = APIRouter(tags=["auth"])


@router.post("/auth/sms-code")
def sms_code(
    payload: SmsCodeRequest,
    request: Request,
    db: Session = Depends(get_db),
    provider=Depends(get_sms_provider),
) -> dict:
    result = send_sms_code(
        db, payload.phone, payload.role, payload.purpose, client_ip(request), provider
    )
    return ok(result.model_dump(by_alias=True))


@router.post("/auth/register")
def register_account(
    payload: RegisterRequest, request: Request, db: Session = Depends(get_db)
) -> dict:
    result = register(
        db, payload.phone, payload.role, payload.code, payload.request_id, payload.password,
        client_ip(request),
    )
    return ok(result.model_dump(by_alias=True))


@router.post("/auth/login")
def login_account(
    payload: LoginRequest, request: Request, db: Session = Depends(get_db)
) -> dict:
    result = login(
        db,
        payload.phone,
        payload.role,
        payload.method,
        payload.password,
        payload.code,
        payload.request_id,
        client_ip(request),
    )
    return ok(result.model_dump(by_alias=True))


@router.post("/auth/password/reset")
def reset_account_password(
    payload: ResetPasswordRequest, request: Request, db: Session = Depends(get_db)
) -> dict:
    result = reset_password(
        db, payload.phone, payload.role, payload.code, payload.request_id, payload.password,
        client_ip(request),
    )
    return ok(result.model_dump(by_alias=True))


@router.post("/auth/logout")
def logout_account(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> dict:
    if not credentials or not credentials.credentials:
        raise ApiError(401, "未登录或会话已失效")
    return ok(logout(db, credentials.credentials).model_dump(by_alias=True))


@router.post("/account/phone")
def account_phone(
    payload: WechatPhoneRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    if user.role != "user":
        raise ApiError(403, "仅普通用户可验证手机号")
    return ok(bind_wechat_phone(db, user, payload.code).model_dump(by_alias=True))
