"""病历资料单份共享接口（前端首期不提供入口，保留后端能力）。"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ok
from app.models import User
from app.services.record_grants import create_grant, list_grants, revoke_grant

router = APIRouter(tags=["grants"])


@router.post("/records/{record_id}/grants")
def post_grant(
    record_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(create_grant(db, user, record_id, payload))


@router.get("/grants")
def get_grants(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    return ok(list_grants(db, user))


@router.post("/grants/{grant_id}/revoke")
def post_revoke_grant(
    grant_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(revoke_grant(db, user, grant_id))
