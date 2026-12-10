"""C-2：AI Provider 配置默认值、新旧覆盖规则与生产约束。"""

import pytest
from pydantic import ValidationError

from app.core.config import Settings, resolve_ai_config


def make_settings(**overrides) -> Settings:
    base = dict(
        app_env="development",
        session_signing_secret="test-session-secret-00000000000000000001",
        phone_lookup_secret="test-phone-secret-0000000000000000000002",
        record_signing_secret="test-record-secret-0000000000000000000003",
        challenge_secret="test-challenge-secret-00000000000000000004",
    )
    base.update(overrides)
    return Settings(**base)


def test_default_mode_is_off():
    cfg = resolve_ai_config(make_settings())
    assert cfg.mode == "off"
    assert cfg.base_url == "" and cfg.model == "" and cfg.api_key == ""


def test_off_mode_ignores_configured_legacy_url():
    cfg = resolve_ai_config(make_settings(ai_agent_url="https://legacy.example"))
    assert cfg.mode == "off"
    # off 模式解析出 base_url 不代表会发请求；Provider 层在 off 下不产生外部调用


def test_openai_requires_all_fields():
    cfg = resolve_ai_config(make_settings(ai_provider_mode="openai", ai_base_url="https://x"))
    assert cfg.mode == "openai"
    assert cfg.model == "" and cfg.api_key == ""  # Provider 层据此返回 NOT_CONFIGURED


def test_new_config_wins_over_legacy():
    cfg = resolve_ai_config(
        make_settings(
            ai_provider_mode="openai",
            ai_base_url="https://new.example/v1",
            ai_model="gpt-test",
            ai_api_key="sk-new",
            ai_agent_url="https://legacy.example",
            ai_agent_token="sk-legacy",
            ai_upstream_timeout=9.0,
        )
    )
    assert cfg.base_url == "https://new.example/v1"
    assert cfg.model == "gpt-test"
    assert cfg.api_key == "sk-new"
    assert cfg.timeout == 30.0
    assert cfg.max_retries == 1


def test_openai_mode_never_reads_legacy_config():
    cfg = resolve_ai_config(
        make_settings(
            ai_provider_mode="openai",
            ai_agent_url="https://legacy.example",
            ai_agent_token="sk-legacy",
        )
    )
    assert cfg.base_url == "" and cfg.api_key == ""  # 不隐式回落旧网关


def test_legacy_mode_explicit():
    cfg = resolve_ai_config(
        make_settings(
            ai_provider_mode="legacy",
            ai_timeout=0.0,
            ai_agent_url="https://legacy.example",
            ai_agent_token="sk-legacy",
            ai_upstream_timeout=9.0,
        )
    )
    assert cfg.mode == "legacy"
    assert cfg.base_url == "https://legacy.example"
    assert cfg.api_key == "sk-legacy"
    assert cfg.timeout == 9.0
    assert "sk-legacy" not in str(cfg.public_dict())


@pytest.mark.parametrize("raw", [" MOCK ", "OpenAI", "LEGACY", "\tOFF\n"])
def test_mode_value_is_normalized(raw):
    expected = raw.strip().lower()
    cfg = resolve_ai_config(make_settings(ai_provider_mode=raw))
    assert cfg.mode == expected


def test_invalid_mode_rejected():
    with pytest.raises(ValidationError):
        make_settings(ai_provider_mode="auto")


def test_production_rejects_mock():
    with pytest.raises(ValidationError, match="mock"):
        make_settings(
            app_env="production",
            ai_provider_mode="mock",
            database_url="mysql+pymysql://u:p@h/db",
            payment_channel="wechat",
            sms_provider="http",
            storage_backend="s3",
            s3_bucket="bucket",
            backup_dir="/tmp/backup",
            wechat_pay_mch_id="mch",
            wechat_pay_api_v3_key="key",
            wechat_pay_private_key_path="/tmp/key.pem",
        )
