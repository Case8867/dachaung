from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.responses import ApiError
from app.core.security import utcnow
from app.models import AuthAttempt


def check_rate(
    db: Session,
    key: str,
    kind: str,
    limit: int,
    window_seconds: int = 60,
    message: str = "请求过于频繁，请稍后再试",
) -> None:
    db.add(AuthAttempt(key_col=key, kind=kind, success=True))
    db.commit()
    count = db.scalar(
        select(func.count(AuthAttempt.id)).where(
            AuthAttempt.key_col == key,
            AuthAttempt.kind == kind,
            AuthAttempt.created_at >= utcnow() - timedelta(seconds=window_seconds),
        )
    )
    if count and count > limit:
        raise ApiError(429, message)
