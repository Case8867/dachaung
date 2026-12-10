from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.database import get_db
from app.core.responses import ApiError
from app.models import User
from app.services.auth import current_user
from sqlalchemy.orm import Session

bearer_scheme = HTTPBearer(auto_error=False)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not credentials or not credentials.credentials:
        raise ApiError(401, "未登录或会话已失效")
    return current_user(db, credentials.credentials)


def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    """第三方支付回调等匿名入口使用：有凭证则解析，无凭证返回 None。"""
    if not credentials or not credentials.credentials:
        return None
    try:
        return current_user(db, credentials.credentials)
    except ApiError:
        return None


def require_staff(*roles: str):
    """后台接口依赖：要求账号带 staff_role，且属于允许的岗位。"""
    allowed = set(roles)

    def dependency(user: User = Depends(get_current_user)) -> User:
        staff_role = getattr(user, "staff_role", "") or ""
        if not staff_role:
            raise ApiError(403, "仅平台员工可访问")
        if allowed and staff_role not in allowed:
            raise ApiError(403, "当前岗位无权访问该功能")
        return user

    return dependency
