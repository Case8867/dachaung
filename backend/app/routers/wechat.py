from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ApiError, ok
from app.models import User
from app.services.wechat_auth import get_me, update_me, wechat_login

router = APIRouter(tags=["wechat"])


@router.post("/auth/wechat")
def post_wechat_login(payload: dict, db: Session = Depends(get_db)) -> dict:
    code = payload.get("code")
    if not isinstance(code, str):
        raise ApiError(422, "登录凭据无效")
    return ok(wechat_login(db, code))


@router.get("/me")
def get_current_me(user: User = Depends(get_current_user)) -> dict:
    return ok(get_me(user))


@router.patch("/me")
def patch_current_me(
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(update_me(db, user, payload))
