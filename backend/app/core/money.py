"""金额处理：数据库与接口一律用整数分，禁止浮点（手册 §19.3）。"""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app.core.responses import ApiError


def yuan_to_cents(value) -> int:
    """把元（int/str/Decimal）转成整数分，四舍五入到分。"""
    if isinstance(value, bool):
        raise ApiError(422, "金额无效")
    try:
        amount = Decimal(str(value).strip())
    except (InvalidOperation, AttributeError, ValueError) as exc:
        raise ApiError(422, "金额无效") from exc
    if amount.is_nan() or amount.is_infinite():
        raise ApiError(422, "金额无效")
    return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def cents_to_yuan(cents: int) -> str:
    """整数分格式化成两位小数的元字符串，供展示与对账使用。"""
    return f"{Decimal(int(cents)) / 100:.2f}"


def require_positive_cents(cents: int, message: str = "金额必须大于 0") -> int:
    if not isinstance(cents, int) or isinstance(cents, bool) or cents <= 0:
        raise ApiError(422, message)
    return cents
