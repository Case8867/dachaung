"""支付、家属代付与支付回调（手册 §8.3–8.5、§20.4）。"""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, get_optional_user
from app.core.responses import ApiError, ok
from app.models import User
from app.schemas.orders import FamilyPaymentRequestInput
from app.services import orders as order_service
from app.services import payments

router = APIRouter(tags=["payments"])


def _order(db: Session, order_id: str, user: User):
    order, full = order_service.order_access(db, order_id, user)
    if not full:
        raise ApiError(403, "无权操作该订单")
    return order


@router.post("/orders/{order_id}/payments")
def post_payment(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = _order(db, order_id, user)
    return ok(payments.pay_order(db, user, order))


@router.get("/orders/{order_id}/payment-status")
def get_payment_status(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = _order(db, order_id, user)
    return ok(payments.payment_status(db, user, order))


@router.get("/orders/{order_id}/payments")
def get_payments(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = _order(db, order_id, user)
    return ok(payments.list_payments(db, order))


@router.post("/orders/{order_id}/family-payment-requests")
def post_family_request(
    order_id: str,
    payload: FamilyPaymentRequestInput,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = _order(db, order_id, user)
    return ok(payments.create_family_request(db, user, order, payload.payer_user_id))


@router.get("/orders/{order_id}/family-payment-request")
def get_family_request(
    order_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    order = _order(db, order_id, user)
    return ok(payments.pending_family_request(db, order))


@router.post("/family-payment-requests/{request_id}/pay")
def post_family_request_pay(
    request_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    return ok(payments.pay_family_request(db, user, request_id))


@router.post("/payments/callback/{channel}")
async def payment_callback(
    channel: str,
    request: Request,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
) -> dict:
    """支付机构回调入口：验签、幂等、金额校验后由服务端决定订单状态。

    Mock 通道额外要求登录身份与代付授权，避免匿名伪造支付成功。
    """
    try:
        payload = await request.json()
    except Exception as exc:
        raise ApiError(422, "回调内容不是合法 JSON") from exc
    if not isinstance(payload, dict):
        raise ApiError(422, "回调内容格式无效")
    return ok(payments.handle_callback(db, channel, payload, viewer=user))
