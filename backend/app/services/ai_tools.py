"""AI 助手工具层（只暴露审核过的读操作与"草稿"）。

安全约束：
- 医院数据只读 MySQL 正式目录（`directory`），不查高德 POI；
- 健康档案必须走现有患者/家庭授权校验，只返回元数据，不返回文件字节；
- 预约只生成**草稿**，必须用户确认，绝不直接创建或支付订单。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import permissions
from app.core.responses import ApiError
from app.models import MedicalRecord, User
from app.services import directory
from app.services.patients import resolve_patient

TOOL_SPECS: list[dict] = [
    {
        "name": "search_hospitals",
        "description": "按关键字/城市搜索平台已核验的医院目录",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "city": {"type": "string"}}},
    },
    {
        "name": "get_hospital_detail",
        "description": "查询医院详情、院区与挂号渠道（正式目录）",
        "parameters": {"type": "object", "properties": {"hospitalId": {"type": "string"}}, "required": ["hospitalId"]},
    },
    {
        "name": "get_departments",
        "description": "查询院区可预约科室",
        "parameters": {"type": "object", "properties": {"branchId": {"type": "string"}}, "required": ["branchId"]},
    },
    {
        "name": "get_health_records",
        "description": "查询当前用户有权查看的就诊人健康资料元数据（不含文件内容）",
        "parameters": {"type": "object", "properties": {"patientId": {"type": "string"}}, "required": ["patientId"]},
    },
    {
        "name": "create_appointment_draft",
        "description": "生成预约草稿（不创建订单、不支付），需用户确认",
        "parameters": {
            "type": "object",
            "properties": {
                "hospitalId": {"type": "string"},
                "department": {"type": "string"},
                "visitDate": {"type": "string"},
            },
            "required": ["hospitalId", "department", "visitDate"],
        },
    },
]


def search_hospitals(db: Session, query: str = "", city: str = "") -> list[dict]:
    rows = directory.list_hospitals(db, city or None)
    query = (query or "").strip()
    result = []
    for item in rows:
        if query and query not in item["name"] and query not in item.get("city", ""):
            continue
        if item.get("status") not in (None, "active"):
            continue
        result.append(
            {
                "hospitalId": item["id"],
                "name": item["name"],
                "city": item.get("city", ""),
                "address": item.get("address", ""),
            }
        )
    return result[:10]


def get_hospital_detail(db: Session, hospital_id: str) -> dict:
    hospital = directory.get_hospital(db, hospital_id)
    if hospital is None:
        raise ApiError(404, "医院不存在")
    return {
        "hospitalId": hospital["id"],
        "name": hospital["name"],
        "city": hospital.get("city", ""),
        "address": hospital.get("address", ""),
        "notice": hospital.get("notice", ""),
        "branches": [
            {"branchId": branch["id"], "name": branch["name"], "address": branch.get("address", "")}
            for branch in directory.list_branches(db, hospital_id)
        ],
    }


def get_departments(db: Session, branch_id: str) -> list[dict]:
    branch = directory.get_branch(db, branch_id)
    if branch is None:
        raise ApiError(404, "院区不存在")
    return directory.list_departments(db, branch_id)


def get_health_records(db: Session, viewer: User, patient_id: str) -> list[dict]:
    profile = resolve_patient(db, viewer, patient_id)
    if profile.id != viewer.id and not permissions.has_permission(
        db, viewer, profile.id, permissions.HEALTH_VIEW
    ):
        raise ApiError(403, "无权查看该就诊人的健康资料")
    rows = db.scalars(
        select(MedicalRecord)
        .where(MedicalRecord.patient_id == profile.id)
        .order_by(MedicalRecord.record_date.desc())
        .limit(20)
    ).all()
    return [
        {
            "recordId": row.id,
            "title": row.title,
            "recordDate": row.record_date.isoformat(),
            "recordType": row.record_type,
            "verificationStatus": row.verification_status,
        }
        for row in rows
    ]


def create_appointment_draft(payload: dict) -> dict:
    """只返回草稿：没有 orderId、没有支付、没有写库。"""
    for field in ("hospitalId", "department", "visitDate"):
        if not str(payload.get(field) or "").strip():
            raise ApiError(422, f"预约草稿缺少 {field}")
    return {
        "status": "DRAFT",
        "requiresUserConfirmation": True,
        "hospitalId": payload["hospitalId"],
        "department": payload["department"],
        "visitDate": payload["visitDate"],
        "note": "草稿不会创建订单；请在小程序确认后自行下单支付。",
    }


def execute_tool(db: Session, viewer: User, name: str, arguments: dict) -> dict:
    if name == "search_hospitals":
        return {"hospitals": search_hospitals(db, arguments.get("query", ""), arguments.get("city", ""))}
    if name == "get_hospital_detail":
        return {"hospital": get_hospital_detail(db, arguments.get("hospitalId", ""))}
    if name == "get_departments":
        return {"departments": get_departments(db, arguments.get("branchId", ""))}
    if name == "get_health_records":
        return {"records": get_health_records(db, viewer, arguments.get("patientId", "self"))}
    if name == "create_appointment_draft":
        return {"draft": create_appointment_draft(arguments)}
    raise ApiError(422, "不支持的工具调用")


# --------------------------------------------------------------------------
# 工具编排层（原 services/llm.py 迁移至此，M7.2.8-C-1）
# --------------------------------------------------------------------------


from typing import Protocol  # noqa: E402

from app.services.ai_prompts import SYSTEM_PROMPT  # noqa: E402
from app.services.llm import AiCallError, NOT_CONFIGURED, error_http  # noqa: E402


class ToolProvider(Protocol):
    name: str

    def complete(self, messages: list[dict], tools: list[dict]) -> dict: ...


class NotConfiguredProvider:
    """工具编排专用默认 Provider；与 llm.OffProvider 共用同一结构化错误。"""

    name = "none"

    def complete(self, messages: list[dict], tools: list[dict]) -> dict:
        raise AiCallError(NOT_CONFIGURED, detail="tool provider not configured")


def _tool_specs() -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": spec["name"],
                "description": spec["description"],
                "parameters": spec["parameters"],
            },
        }
        for spec in TOOL_SPECS
    ]


def handle_message(
    db: Session,
    viewer: User,
    message: str,
    provider: ToolProvider | None = None,
    history: list[dict] | None = None,
) -> dict:
    """单轮对话：最多执行一个工具，返回回复与是否需用户确认。"""
    if not (message or "").strip():
        raise ApiError(422, "消息不能为空")
    engine = provider or NotConfiguredProvider()
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(history or [])
    messages.append({"role": "user", "content": message})
    try:
        decision = engine.complete(messages, _tool_specs())
    except AiCallError as exc:
        status, message = error_http(exc.code)
        raise ApiError(status, message) from exc

    tool_name = decision.get("tool")
    if not tool_name:
        return {
            "reply": decision.get("content", ""),
            "tool": None,
            "result": None,
            "requiresConfirmation": False,
        }

    if tool_name not in {spec["name"] for spec in TOOL_SPECS}:
        raise ApiError(422, "模型请求了未授权的工具")

    result = execute_tool(db, viewer, tool_name, decision.get("arguments") or {})
    confirmation = tool_name == "create_appointment_draft"
    return {
        "reply": decision.get("content", ""),
        "tool": tool_name,
        "result": result,
        "requiresConfirmation": confirmation,
    }
