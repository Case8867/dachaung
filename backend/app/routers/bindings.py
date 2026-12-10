from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.responses import ok
from app.models import User
from app.schemas.bindings import InviteRedeemRequest, PhoneLookupRequest, TargetRequest
from app.services.bindings import (
    accept_binding,
    create_binding,
    create_invite,
    list_bindings,
    lookup_phone,
    redeem_invite,
    reject_binding,
    revoke_binding,
)

router = APIRouter(tags=["bindings"])


@router.post("/bindings/lookup-phone")
def lookup_binding_phone(
    payload: PhoneLookupRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(lookup_phone(db, user, payload.phone))


@router.get("/bindings")
def get_bindings(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict:
    return ok(list_bindings(db, user))


@router.post("/bindings")
def post_binding(
    payload: TargetRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(create_binding(db, user, payload.target_id))


@router.post("/bindings/invites")
def post_invite(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict:
    return ok(create_invite(db, user))


@router.post("/bindings/invites/redeem")
def post_redeem(
    payload: InviteRedeemRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(redeem_invite(db, user, payload.token))


@router.post("/bindings/{binding_id}/accept")
def post_accept(
    binding_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(accept_binding(db, user, binding_id))


@router.post("/bindings/{binding_id}/reject")
def post_reject(
    binding_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(reject_binding(db, user, binding_id))


@router.post("/bindings/{binding_id}/revoke")
def post_revoke(
    binding_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(revoke_binding(db, user, binding_id))
