"""套餐与报价（手册 §5、§8.5）。"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ok
from app.models import User
from app.services.pricing import list_packages, quote

router = APIRouter(tags=["packages"])


@router.get("/packages")
def get_packages(
    db: Session = Depends(get_db), _: User = Depends(get_current_user)
) -> dict:
    return ok(list_packages(db))


@router.get("/packages/{package_id}/quote")
def get_quote(
    package_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    return ok(quote(db, package_id))
