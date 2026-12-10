import os
import shutil
import sys
from pathlib import Path

import pytest

BASE_DIR = Path(__file__).resolve().parents[1]

# 测试上传的图片写到工作区根目录下的临时目录：
# 该目录由测试进程自动创建，避免依赖带有历史文件的 tests/record_files。
RECORD_STORAGE = BASE_DIR.parent / ".pytest-records"
shutil.rmtree(RECORD_STORAGE, ignore_errors=True)
RECORD_STORAGE.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(BASE_DIR))

os.environ.update(
    {
        "APP_ENV": "development",
        "DATABASE_URL": "sqlite:///:memory:",
        "AUTO_CREATE_TABLES": "true",
        "SMS_PROVIDER": "console",
        "SESSION_TTL_SECONDS": "7200",
        "SMS_RESEND_SECONDS": "60",
        "SMS_TTL_SECONDS": "300",
        "SMS_MAX_ATTEMPTS": "5",
        "SMS_HOURLY_LIMIT": "10",
        "SMS_DAILY_LIMIT": "30",
        "SMS_IP_HOURLY_LIMIT": "80",
        "AUTH_FAILURE_WINDOW_SECONDS": "300",
        "AUTH_FAILURE_PHONE_LIMIT": "10",
        "AUTH_FAILURE_IP_LIMIT": "60",
        "RECORD_STORAGE_PATH": str(RECORD_STORAGE),
        "PUBLIC_BASE_URL": "http://testserver",
        # 指定邀请有效期属于【待配置】项；测试显式配置后才会开放该功能
        "INVITE_TTL_MINUTES": "15",
        # 测试默认关闭调试登录，避免受本机 .env 影响；需要时应显式 monkeypatch
        "DEBUG_LOGIN_ENABLED": "false",
    }
)
from fastapi.testclient import TestClient  # noqa: E402

from app.core.database import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402
from app.services.catalog_seed import import_directory, load_directory  # noqa: E402
from app.services.pricing import ensure_packages, set_commission, set_price  # noqa: E402
from app.services.sms import get_sms_provider  # noqa: E402


class CaptureSms:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    def send(self, phone: str, code: str, purpose: str) -> None:
        self.sent.append((phone, code, purpose))

    @property
    def last_code(self) -> str:
        return self.sent[-1][1]


@pytest.fixture
def sms() -> CaptureSms:
    provider = CaptureSms()
    app.dependency_overrides[get_sms_provider] = lambda: provider
    yield provider
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def clean_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        import_directory(db, load_directory())
        # 价格/抽成在生产属于【待配置】；测试里显式给一份可断言的价格
        ensure_packages(db)
        set_price(db, "normal", 19900)
        set_price(db, "full", 39900)
        set_commission(db, 1200)
    yield


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client
