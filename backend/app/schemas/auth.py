from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Role = Literal["user", "guide"]
Purpose = Literal["login", "register", "reset"]


class CamelModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class SmsCodeRequest(CamelModel):
    phone: str
    role: Role
    purpose: Purpose


class SmsCodeResponse(CamelModel):
    request_id: str = Field(alias="requestId")
    resend_after: int = Field(alias="resendAfter")
    expires_in: int = Field(alias="expiresIn")


class RegisterRequest(CamelModel):
    phone: str
    role: Role
    code: str = Field(pattern=r"^\d{6}$")
    request_id: str = Field(alias="requestId", min_length=1, max_length=64)
    password: str


class RegisterResponse(CamelModel):
    registered: bool
    role: Role
    review_status: str = Field(alias="reviewStatus")


class LoginRequest(CamelModel):
    phone: str
    role: Role
    method: Literal["password", "sms"]
    password: str | None = None
    code: str | None = Field(default=None, pattern=r"^\d{6}$")
    request_id: str | None = Field(alias="requestId", default=None, max_length=64)

    @model_validator(mode="after")
    def check_method_fields(self) -> "LoginRequest":
        if self.method == "password":
            if not self.password:
                raise ValueError("密码登录必须提供 password")
            if self.code is not None or self.request_id is not None:
                raise ValueError("密码登录不能携带验证码字段")
        else:
            if not self.code or not self.request_id:
                raise ValueError("验证码登录必须提供 code 和 requestId")
            if self.password is not None:
                raise ValueError("验证码登录不能携带 password")
        return self


class LoginUser(CamelModel):
    id: str
    name: str
    masked_phone: str = Field(alias="maskedPhone")
    phone_verified: bool = Field(alias="phoneVerified")


class LoginSession(CamelModel):
    token: str
    role: Role
    user: LoginUser


class ResetPasswordRequest(CamelModel):
    phone: str
    role: Role
    code: str = Field(pattern=r"^\d{6}$")
    request_id: str = Field(alias="requestId", min_length=1, max_length=64)
    password: str


class OkResponse(CamelModel):
    ok: bool


class WechatLoginRequest(CamelModel):
    """微信登录：正式 code，或调试阶段的 device:xxx 稳定标识。"""

    code: str = Field(min_length=1, max_length=256)


class WechatPhoneRequest(CamelModel):
    code: str = Field(min_length=1, max_length=256)


class WechatPhoneResponse(CamelModel):
    verified: bool
    masked_phone: str = Field(alias="maskedPhone")
