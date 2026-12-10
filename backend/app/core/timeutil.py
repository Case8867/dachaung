"""时间统一处理：数据库存 naive UTC，接口出入参用北京时间。

之前建单走 `-8h`、改期却直接把本地时间落库，导致同一字段两条路径口径不一致
（改期后就诊时间偏 8 小时）。所有"本地时间字符串 → UTC"的解析一律走这里；
UTC → 北京时间的展示继续用 `app.core.security.beijing_string`。
"""

from datetime import date, datetime, timedelta

from app.core.responses import ApiError

BEIJING_OFFSET = timedelta(hours=8)


def now_utc() -> datetime:
    """当前 UTC 时间（naive），与历史数据保持一致。"""
    from app.core.security import utcnow

    return utcnow()


def parse_local_datetime(value: str) -> datetime:
    """把 `YYYY-MM-DD HH:mm`（北京时间）解析成 naive UTC。"""
    text = (value or "").strip()
    try:
        local = datetime.strptime(text, "%Y-%m-%d %H:%M")
    except ValueError as exc:
        raise ApiError(422, "时间格式无效，应为 YYYY-MM-DD HH:mm") from exc
    return local - BEIJING_OFFSET


def parse_local_date(value: str) -> date:
    """把 `YYYY-MM-DD` 解析成日期。"""
    text = (value or "").strip()
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ApiError(422, "日期格式无效，应为 YYYY-MM-DD") from exc


def today_local() -> date:
    return (now_utc() + BEIJING_OFFSET).date()


def parse_expiry(value: str) -> datetime:
    """授权到期时间：接受 `YYYY-MM-DD`（当天 23:59）或 `YYYY-MM-DD HH:mm`。"""
    text = (value or "").strip()
    if len(text) == 10:
        local = datetime.strptime(text, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
        return local - BEIJING_OFFSET
    return parse_local_datetime(text)


def require_future(utc_value: datetime, message: str = "就诊时间必须晚于当前时间") -> datetime:
    if utc_value <= now_utc():
        raise ApiError(422, message)
    return utc_value
