import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_CN_MOBILE = re.compile(r"^1[3-9]\d{9}$")
_E164_CN = re.compile(r"^\+86(1[3-9]\d{9})$")
_PASSWORD_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4, hash_len=32, salt_len=16)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def beijing_string(value: datetime, with_seconds: bool = False) -> str:
    local = value + timedelta(hours=8)
    return local.strftime("%Y-%m-%d %H:%M:%S" if with_seconds else "%Y-%m-%d %H:%M")


def utf16_length(value: str) -> int:
    return len(value.encode("utf-16-le")) // 2


def normalize_cn_phone(raw: str) -> str:
    value = (raw or "").strip().replace(" ", "").replace("-", "")
    if _CN_MOBILE.fullmatch(value):
        return "+86" + value
    matched = _E164_CN.fullmatch(value)
    if matched:
        return "+86" + matched.group(1)
    raise ValueError("手机号格式无效")


def mask_phone(normalized: str) -> str:
    digits = normalized[-11:]
    return f"{digits[:3]}****{digits[-4:]}"


def phone_lookup_key(normalized: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), normalized.encode("utf-8"), hashlib.sha256).hexdigest()


def digest_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def new_request_id() -> str:
    return secrets.token_urlsafe(18)


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(10)}"


def hash_password(password: str) -> str:
    return _PASSWORD_HASHER.hash(password)


def verify_password(password: str, stored: str) -> bool:
    try:
        return _PASSWORD_HASHER.verify(stored, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def validate_password_format(password: str) -> bool:
    length = utf16_length(password or "")
    return 8 <= length <= 32 and not any(char.isspace() for char in password)


def make_challenge_code(secret: str, request_id: str, phone_key: str, code: str) -> str:
    payload = f"{request_id}|{phone_key}|{code}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def codes_match(expected: str, provided: str) -> bool:
    return hmac.compare_digest(expected, provided)


def make_invite_digest(secret: str, token: str) -> str:
    return hmac.new(secret.encode("utf-8"), token.encode("utf-8"), hashlib.sha256).hexdigest()


def make_record_signature(secret: str, storage_key: str, expires: int) -> str:
    payload = f"{storage_key}|{expires}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
