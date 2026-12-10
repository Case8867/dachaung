import secrets
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core import metrics
from app.core.config import get_settings
from app.core.database import init_db
from app.core.responses import register_exception_handlers
from app.routers import (
    admin,
    admin_catalog,
    admin_directory,
    admin_finance,
    admin_provider,
    agent,
    ai,
    auth,
    bindings,
    chat,
    directory,
    fulfillment,
    grants,
    guide,
    health,
    health_records,
    matching,
    medication,
    meeting,
    messages,
    orders,
    ops,
    packages,
    patients,
    payments,
    records,
    reminders,
    reports,
    wechat,
)

settings = get_settings()


def should_migrate_on_startup(settings) -> bool:
    """生产环境禁止随服务启动改结构；必须显式执行迁移命令。"""
    return settings.app_env != "production" and bool(settings.run_migrations_on_startup)


@asynccontextmanager
async def lifespan(_: FastAPI):
    # 生产环境不在服务启动时自动建表/迁移：由发布流程执行
    # `python scripts/db_migrate.py upgrade --backup`，避免多实例并发改结构。
    if should_migrate_on_startup(settings):
        init_db()
    yield


app = FastAPI(title="安程医伴后端", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
register_exception_handlers(app)
app.include_router(health.router, prefix="/api/v1")
app.include_router(auth.router, prefix="/api/v1")
app.include_router(directory.router, prefix="/api/v1")
app.include_router(bindings.router, prefix="/api/v1")
app.include_router(patients.router, prefix="/api/v1")
app.include_router(packages.router, prefix="/api/v1")
app.include_router(orders.router, prefix="/api/v1")
app.include_router(payments.router, prefix="/api/v1")
app.include_router(matching.router, prefix="/api/v1")
app.include_router(fulfillment.router, prefix="/api/v1")
app.include_router(admin.router, prefix="/api/v1")
app.include_router(admin_directory.router, prefix="/api/v1")
app.include_router(admin_provider.router, prefix="/api/v1")
app.include_router(admin_catalog.router, prefix="/api/v1")
app.include_router(admin_finance.router, prefix="/api/v1")
app.include_router(meeting.router, prefix="/api/v1")
app.include_router(chat.router, prefix="/api/v1")
app.include_router(records.router, prefix="/api/v1")
app.include_router(health_records.router, prefix="/api/v1")
app.include_router(reminders.router, prefix="/api/v1")
app.include_router(medication.router, prefix="/api/v1")
app.include_router(reports.router, prefix="/api/v1")
app.include_router(agent.router, prefix="/api/v1")
app.include_router(ai.router, prefix="/api/v1")
app.include_router(guide.router, prefix="/api/v1")
app.include_router(wechat.router, prefix="/api/v1")
app.include_router(grants.router, prefix="/api/v1")
app.include_router(messages.router, prefix="/api/v1")
app.include_router(ops.router, prefix="/api/v1")


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = secrets.token_hex(8)
    started = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
    except Exception:
        metrics.inc("app_errors_total")
        response = JSONResponse(status_code=500, content={"code": 500, "message": "服务内部错误"})
    finally:
        route = request.scope.get("route")
        path = getattr(route, "path", request.url.path)
        if path != "/api/v1/metrics":
            labels = {"method": request.method, "route": path, "status": str(status_code)}
            metrics.inc("http_requests_total", labels)
            metrics.observe(
                "http_request_duration_seconds",
                time.perf_counter() - started,
                {"method": request.method, "route": path},
            )
            if status_code >= 500:
                metrics.inc("app_errors_total", {"route": path})
    response.headers["X-Request-ID"] = request_id
    return response


@app.get("/")
def root() -> dict:
    return {"code": 0, "message": "ok", "data": {"service": "ancheng-yiban"}}
