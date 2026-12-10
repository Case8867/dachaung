from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = Field(default="development", pattern="^(development|production)$")
    database_url: str = "sqlite:///./app.db"
    auto_create_tables: bool = True
    # 服务启动时是否自动迁移；生产固定关闭，改由发布流程执行迁移命令
    run_migrations_on_startup: bool = True

    session_signing_secret: str = "dev-session-secret-change-me-000000"
    phone_lookup_secret: str = "dev-phone-secret-change-me-00000000"
    record_signing_secret: str = "dev-record-secret-change-me-00000000"
    challenge_secret: str = "dev-challenge-secret-change-me-0000000"

    sms_provider: str = Field(default="console", pattern="^(console|http|none)$")
    sms_http_url: str = ""
    sms_http_token: str = ""
    sms_sender_name: str = ""

    session_ttl_seconds: int = 7200
    sms_resend_seconds: int = 60
    sms_ttl_seconds: int = 300
    sms_max_attempts: int = 5
    sms_hourly_limit: int = 10
    sms_daily_limit: int = 30
    sms_ip_hourly_limit: int = 80
    auth_failure_window_seconds: int = 300
    auth_failure_phone_limit: int = 10
    auth_failure_ip_limit: int = 60

    wechat_app_id: str = ""
    wechat_app_secret: str = ""
    public_base_url: str = ""
    tencent_map_key: str = ""
    directory_file: str = ""
    record_storage_path: str = ""
    record_signature_ttl: int = 300
    # 文件存储：local（单机开发）| s3（生产私有对象存储）
    storage_backend: str = Field(default="local", pattern="^(local|s3)$")
    s3_endpoint: str = ""
    s3_bucket: str = ""
    s3_region: str = ""
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_use_ssl: bool = True
    # 下载令牌有效期（秒），比签名 URL 更短且下载时二次校验
    download_token_ttl_seconds: int = 300
    # AI Provider（M7.2.8-C-2）：off / mock / openai；默认 off，不自动启用 Mock
    ai_provider_mode: str = Field(default="off", pattern="^(off|mock|openai|legacy)$")
    ai_base_url: str = ""
    ai_model: str = ""
    ai_api_key: str = ""
    ai_timeout: float = 30.0
    ai_max_retries: int = Field(default=1, ge=0, le=5)
    # 旧版自定义网关配置：仅用于显式 AI_PROVIDER_MODE=legacy。
    # openai 模式不读取以下变量，配置不完整时也不回落到旧网关；后续版本将移除。
    ai_agent_url: str = ""
    ai_agent_token: str = ""
    ai_upstream_timeout: float = 0.0
    cors_origins: str = "*"

    # 交易与履约（手册 §8.3、§8.4、§10.3、§21.1）
    # 调试登录（device:/mock-guide）开关：默认关闭，仅开发环境显式开启时生效
    debug_login_enabled: bool = False
    payment_channel: str = "mock"
    wechat_pay_mch_id: str = ""
    wechat_pay_api_v3_key: str = ""
    wechat_pay_cert_serial: str = ""
    wechat_pay_private_key_path: str = ""
    order_pay_window_minutes: int = 120
    family_pay_request_minutes: int = 30
    completion_confirm_hours: int = 24
    # 【待配置】指定陪诊师邀请有效期；未配置时不开放指定邀请
    invite_ttl_minutes: int | None = None
    # 【待配置】普通订单无人接单转客服的等待时长；未配置时不做自动兜底
    rematch_wait_minutes: int | None = None
    job_tick_seconds: int = 30
    # 高德地图（只存后端环境变量，禁止下发到小程序）
    amap_key: str = ""
    amap_timeout_seconds: int = 5
    amap_cache_ttl_seconds: int = 300
    # 地图视野查询单次最多返回的医院数
    map_marker_limit: int = 100
    # 定时备份（每日一次），目录必须与数据库数据目录分开
    backup_dir: str = ""
    backup_hour: int = 3
    backup_keep_days: int = 7

    @property
    def directory_path(self) -> Path:
        if self.directory_file:
            path = Path(self.directory_file)
            return path if path.is_absolute() else BASE_DIR / path
        return BASE_DIR / "data" / "directory.json"

    @property
    def record_storage_dir(self) -> Path:
        path = Path(self.record_storage_path or "data/records")
        return path if path.is_absolute() else BASE_DIR / path

    @field_validator("ai_provider_mode", mode="before")
    @classmethod
    def normalize_ai_provider_mode(cls, value):
        """模式值容忍大小写与首尾空白；未知值仍由 Field pattern 拒绝。"""
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @model_validator(mode="after")
    def validate_production(self) -> "Settings":
        if self.app_env != "production":
            return self
        if not self.database_url.startswith("mysql+pymysql://"):
            raise ValueError("production 必须使用 mysql+pymysql:// 数据库连接")
        secrets = [
            self.session_signing_secret,
            self.phone_lookup_secret,
            self.record_signing_secret,
            self.challenge_secret,
        ]
        if len(set(secrets)) != len(secrets):
            raise ValueError("生产环境四种密钥必须互不相同")
        for value in secrets:
            if len(value) < 32 or "change-me" in value:
                raise ValueError("生产环境密钥长度不足或仍为开发默认值")
        if self.sms_provider == "console":
            raise ValueError("生产环境禁止使用 console 短信通道")
        if self.payment_channel != "wechat":
            raise ValueError("生产环境必须使用微信支付通道")
        if self.debug_login_enabled:
            raise ValueError("生产环境禁止开启调试登录")
        if self.ai_provider_mode == "mock":
            raise ValueError("生产环境禁止启用 AI mock 模式")
        if self.storage_backend != "s3" or not self.s3_bucket:
            raise ValueError("生产环境必须使用 S3 兼容私有对象存储并配置 S3_BUCKET")
        if not self.backup_dir:
            raise ValueError("生产环境必须配置 BACKUP_DIR（且不能与数据库目录相同）")
        if not (self.wechat_pay_mch_id and self.wechat_pay_api_v3_key):
            raise ValueError("生产环境必须配置微信支付商户号与 APIv3 密钥")
        for value in (
            self.wechat_pay_api_v3_key,
            self.wechat_pay_private_key_path,
        ):
            if not value:
                raise ValueError("生产环境微信支付配置不完整")
        return self


@dataclass(frozen=True)
class AiRuntimeConfig:
    """AI Provider 运行时配置；仅含非敏感字段，api_key 永不参与序列化/日志。"""

    mode: str
    base_url: str
    model: str
    api_key: str = field(repr=False)
    timeout: float
    max_retries: int

    def public_dict(self) -> dict:
        """可安全进入日志/响应的字段（不含 key）。"""
        return {
            "mode": self.mode,
            "baseUrl": self.base_url,
            "model": self.model,
            "timeout": self.timeout,
            "maxRetries": self.max_retries,
        }


def resolve_ai_config(settings: Settings) -> AiRuntimeConfig:
    """按显式模式解析配置（确定、可测试；C-3.1 取消隐式回落）：

    - off    → 不产生任何外部请求，其余字段可为空；
    - mock   → mock 来源标识固定；生产环境由 validator 拒绝；
    - openai → 仅使用新配置 AI_BASE_URL / AI_MODEL / AI_API_KEY；
               任一缺失即配置不完整（NOT_CONFIGURED），**不读取旧网关变量**；
    - legacy → 仅使用旧配置 AI_AGENT_URL / AI_AGENT_TOKEN，需显式选择；
               AI_AGENT_URL 缺失即 NOT_CONFIGURED；
    - timeout：AI_TIMEOUT>0 优先，否则用 AI_UPSTREAM_TIMEOUT，最后默认 15s；
    - retries：AI_MAX_RETRIES。

    任何模式都不因配置缺失而自动切换到其它模式（尤其不会回落到 mock）。
    """
    mode = settings.ai_provider_mode
    if mode == "openai":
        base_url = settings.ai_base_url.strip()
        model = settings.ai_model.strip()
        api_key = settings.ai_api_key.strip()
    elif mode == "legacy":
        base_url = settings.ai_agent_url.strip()
        model = settings.ai_model.strip()  # 仅作记录用途，不参与旧协议请求体
        api_key = settings.ai_agent_token.strip()
    else:
        base_url = ""
        model = ""
        api_key = ""
    timeout = settings.ai_timeout if settings.ai_timeout > 0 else settings.ai_upstream_timeout
    if timeout <= 0:
        timeout = 15.0
    return AiRuntimeConfig(
        mode=mode,
        base_url=base_url,
        model=model,
        api_key=api_key,
        timeout=timeout,
        max_retries=settings.ai_max_retries,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
