"""支付、退款、结算与订单版本（手册 §7.6、§8.3–8.5、§10、§19.2）。

金额一律整数分。支付结果以服务端回调/查单为准，客户端"支付成功"只用于跳转。
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.security import utcnow

PAYMENT_SELF = "self"
PAYMENT_FAMILY = "family"
PAYMENT_UPGRADE = "upgrade"

PAYMENT_UNPAID = "UNPAID"
PAYMENT_PAYING = "PAYING"
PAYMENT_PAID = "PAID"
PAYMENT_PAY_FAILED = "PAY_FAILED"
PAYMENT_REFUND_PENDING = "REFUND_PENDING"
PAYMENT_REFUNDED = "REFUNDED"
PAYMENT_PARTIALLY_REFUNDED = "PARTIALLY_REFUNDED"

# 退款单自身状态：提交申请 ≠ 退款成功
REFUND_REQUESTED = "REQUESTED"
REFUND_FAILED = "REFUND_FAILED"

REQUEST_PENDING = "PENDING"
REQUEST_PAID = "PAID"
REQUEST_EXPIRED = "EXPIRED"
REQUEST_CANCELLED = "CANCELLED"

ASSIGNMENT_POOL = "pool"
ASSIGNMENT_DIRECT = "direct"
ASSIGNMENT_REPLACEMENT = "replacement"


class PaymentOrder(Base):
    __tablename__ = "payment_orders"
    __table_args__ = (
        UniqueConstraint("merchant_trade_no", name="uq_payment_trade_no"),
        UniqueConstraint("idempotency_key", name="uq_payment_idempotency"),
        Index("ix_payment_order", "order_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(48), ForeignKey("orders.id"), index=True)
    payer_user_id: Mapped[str] = mapped_column(String(48), ForeignKey("users.id"), index=True)
    payment_type: Mapped[str] = mapped_column(String(16), default=PAYMENT_SELF)
    amount_cents: Mapped[int] = mapped_column(Integer)
    channel: Mapped[str] = mapped_column(String(16), default="mock")
    merchant_trade_no: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(96))
    status: Mapped[str] = mapped_column(String(24), default=PAYMENT_UNPAID, index=True)
    prepay_json: Mapped[dict] = mapped_column(JSON, default=dict)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PaymentCallback(Base):
    __tablename__ = "payment_callbacks"
    __table_args__ = (UniqueConstraint("channel", "trade_no", name="uq_callback_trade"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    channel: Mapped[str] = mapped_column(String(16))
    trade_no: Mapped[str] = mapped_column(String(64))
    merchant_trade_no: Mapped[str] = mapped_column(String(64), index=True)
    body_hash: Mapped[str] = mapped_column(String(64), default="")
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    handled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    late: Mapped[bool] = mapped_column(Boolean, default=False)
    raw_status: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class FamilyPaymentRequest(Base):
    __tablename__ = "family_payment_requests"
    __table_args__ = (Index("ix_family_pay_order", "order_id", "status"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(48), ForeignKey("orders.id"), index=True)
    requester_user_id: Mapped[str] = mapped_column(String(48), ForeignKey("users.id"))
    payer_user_id: Mapped[str] = mapped_column(String(48), ForeignKey("users.id"), index=True)
    amount_cents: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default=REQUEST_PENDING, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Refund(Base):
    __tablename__ = "refunds"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(48), ForeignKey("orders.id"), index=True)
    payment_id: Mapped[str] = mapped_column(String(48), ForeignKey("payment_orders.id"), index=True)
    amount_cents: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(200), default="")
    # REQUESTED（已提交）→ REFUND_PENDING（渠道处理中）→ REFUNDED / REFUND_FAILED
    status: Mapped[str] = mapped_column(String(24), default=PAYMENT_REFUND_PENDING, index=True)
    channel_refund_no: Mapped[str] = mapped_column(String(64), default="")
    # 渠道返回的退款单号（微信 refund_id），与本地单号区分
    channel_refund_id: Mapped[str] = mapped_column(String(64), default="")
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    failure_reason: Mapped[str] = mapped_column(String(200), default="")
    operator_id: Mapped[str] = mapped_column(String(48), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ProviderSettlement(Base):
    __tablename__ = "provider_settlements"
    __table_args__ = (UniqueConstraint("order_id", name="uq_settlement_order"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(48), ForeignKey("orders.id"), index=True)
    provider_id: Mapped[str] = mapped_column(String(48), index=True)
    gross_cents: Mapped[int] = mapped_column(Integer)
    commission_cents: Mapped[int] = mapped_column(Integer, default=0)
    net_cents: Mapped[int] = mapped_column(Integer, default=0)
    commission_rule_id: Mapped[str] = mapped_column(String(48), default="")
    # 已生效退款累计额（用于按"已支付−已退"重算可结算金额，M7.2.5）
    refunded_cents: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # 账本状态：INITIATED（应付）→ SETTLED（已入账）/ CANCELLED；不代表真实到账
    status: Mapped[str] = mapped_column(String(24), default="INITIATED", index=True)
    # 实际出款：UNPAID → PAID（必须记录凭证号/渠道/时间）
    payout_status: Mapped[str] = mapped_column(String(16), default="UNPAID", index=True)
    payout_ref: Mapped[str] = mapped_column(String(64), default="")
    payout_channel: Mapped[str] = mapped_column(String(32), default="")
    paid_out_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    initiated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# 出款后退款的追偿状态（M7.2.6）
RECOVERY_PENDING = "PENDING"
RECOVERY_PARTIAL = "PARTIAL"
RECOVERY_DONE = "RECOVERED"


class SettlementRecovery(Base):
    """已出款结算发生退款后的追偿台账。

    不改写原结算金额与出款事实；每条退款生成一条追偿记录，
    `(settlement_id, refund_id)` 唯一保证幂等，不重复抵扣。
    """

    __tablename__ = "settlement_recoveries"
    __table_args__ = (
        UniqueConstraint("settlement_id", "refund_id", name="uq_recovery_refund"),
        Index("ix_recovery_settlement", "settlement_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    settlement_id: Mapped[str] = mapped_column(
        String(48), ForeignKey("provider_settlements.id"), index=True
    )
    refund_id: Mapped[str] = mapped_column(String(48), ForeignKey("refunds.id"), index=True)
    order_id: Mapped[str] = mapped_column(String(48), ForeignKey("orders.id"), index=True)
    provider_id: Mapped[str] = mapped_column(String(48), default="")
    amount_cents: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default=RECOVERY_PENDING, index=True)
    recovered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    note: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class OrderVersion(Base):
    __tablename__ = "order_versions"
    __table_args__ = (
        UniqueConstraint("order_id", "version", name="uq_order_version"),
        Index("ix_order_version_order", "order_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(48), ForeignKey("orders.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    before_json: Mapped[dict] = mapped_column(JSON, default=dict)
    after_json: Mapped[dict] = mapped_column(JSON, default=dict)
    change_type: Mapped[str] = mapped_column(String(32), default="update")
    reason: Mapped[str] = mapped_column(String(200), default="")
    operator_id: Mapped[str] = mapped_column(String(48), default="")
    user_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ProviderInvitation(Base):
    __tablename__ = "provider_invitations"
    __table_args__ = (Index("ix_invitation_provider", "provider_id", "status"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(48), ForeignKey("orders.id"), index=True)
    provider_id: Mapped[str] = mapped_column(String(48), index=True)
    status: Mapped[str] = mapped_column(String(16), default="INVITED", index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ProviderAssignment(Base):
    __tablename__ = "provider_assignments"
    __table_args__ = (Index("ix_assignment_order", "order_id", "status"),)

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(48), ForeignKey("orders.id"), index=True)
    provider_id: Mapped[str] = mapped_column(String(48), index=True)
    assignment_type: Mapped[str] = mapped_column(String(16), default=ASSIGNMENT_POOL)
    status: Mapped[str] = mapped_column(String(16), default="active")
    accepted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    released_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    change_reason: Mapped[str] = mapped_column(String(200), default="")
