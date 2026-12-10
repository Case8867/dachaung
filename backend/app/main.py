import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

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
    packages,
    patients,
    payments,
    records,
    reminders,
    reports,
    wechat,
)

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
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
app.include_router(guide.router, prefix="/api/v1")
app.include_router(wechat.router, prefix="/api/v1")
app.include_router(grants.router, prefix="/api/v1")
app.include_router(messages.router, prefix="/api/v1")


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = secrets.token_hex(8)
    try:
        response = await call_next(request)
    except Exception:
        response = JSONResponse(status_code=500, content={"code": 500, "message": "服务内部错误"})
    response.headers["X-Request-ID"] = request_id
    return response


@app.get("/")
def root() -> dict:
    return {"code": 0, "message": "ok", "data": {"service": "ancheng-yiban"}}
