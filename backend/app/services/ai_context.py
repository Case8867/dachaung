"""AI 健康上下文构建（M7.2.8-D-1）。

严格边界：
- 仅复用 `ai_profile_access` 做 AI 专属授权校验；**不**使用 HEALTH_VIEW /
  active_codes（后者对代建 owner 返回全量权限码，会误放行）；
- **不复用** `ai_tools.get_health_records`（只校验 HEALTH_VIEW 且不过滤未核验）；
- 只取已核验病历的字段白名单元数据，排除 `UNVERIFIED_STATES`；
- 患者姓名脱敏、storage_key/文件内容/完整请求地址绝不进入上下文或审计；
- 外发由会话 `context_enabled` + 请求 `use_context` 双开关控制，默认关闭；
- 审计仅记录类别、条数、患者 ID、模型名，不记录用户正文或资料正文。
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import states
from app.core.access import require_ai_profile_read
from app.core.audit import write_audit
from app.models import AiConversation, MedicalRecord, PatientProfile, User
from app.models.patient import PROFILE_ACTIVE

# 字段白名单：仅这些字段可进入模型上下文（均为元数据，不含正文/文件/密钥）
ALLOWED_FIELDS = ("record_date", "hospital", "department", "record_type", "title")

MAX_RECORDS = 10
MAX_FIELD_CHARS = 120


def _mask(value: str) -> str:
    """脱敏：只保留必要的通用描述，不输出任何具体身份信息。"""
    text = (value or "").strip()
    if not text:
        return ""
    return "已脱敏" if len(text) > 2 else "*"


def build_ai_context(
    db: Session,
    viewer: User,
    conversation: AiConversation,
    *,
    use_context: bool,
    model: str = "",
) -> dict:
    """构建健康上下文。

    返回：
    - enabled: 是否实际注入；
    - reason: NOT_ENABLED / OK；
    - blocks: 可安全发给模型的元数据块列表；
    - refs: 资料引用 ID（仅 ID，供 message.context_refs 持久化）；
    - audit_resource: 审计用患者 ID。

    双开关关闭时零读取、零审计、零模型注入（保持 A/B 阶段 NOT_ENABLED 语义）。
    """
    if not use_context or not bool(conversation.context_enabled):
        return {"enabled": False, "reason": "NOT_ENABLED", "blocks": [], "refs": []}

    # AI 专属授权：代建 owner 不自动放行；未授权在模型调用前 403
    require_ai_profile_read(db, viewer, conversation.patient_id)

    profile = db.get(PatientProfile, conversation.patient_id)
    if profile is None or profile.status != PROFILE_ACTIVE:
        return {"enabled": False, "reason": "NOT_ENABLED", "blocks": [], "refs": []}

    rows = db.scalars(
        select(MedicalRecord)
        .where(
            MedicalRecord.patient_id == conversation.patient_id,
            MedicalRecord.verification_status.notin_(states.UNVERIFIED_STATES),
        )
        .order_by(MedicalRecord.created_at.desc())
        .limit(MAX_RECORDS)
    ).all()

    blocks: list[dict] = []
    refs: list[str] = []
    for row in rows:
        item: dict = {}
        for field in ALLOWED_FIELDS:
            value = getattr(row, field, "")
            if isinstance(value, date):
                value = value.isoformat()
            text = str(value or "").strip()[:MAX_FIELD_CHARS]
            if text:
                item[field] = _mask(text) if field == "title" else text
        if not item:
            continue
        blocks.append(item)
        refs.append(row.id)

    write_audit(
        db,
        viewer,
        action="ai.context.build",
        resource_type="ai_conversation",
        resource_id=conversation.id,
        purpose="AI 健康上下文（已核验元数据，白名单+脱敏）",
        result="ok",
        detail={
            "patient_id": conversation.patient_id,
            "record_count": len(refs),
            "model": model[:64],
        },
    )
    return {
        "enabled": bool(blocks),
        "reason": "OK" if blocks else "NO_VERIFIED_RECORDS",
        "blocks": blocks,
        "refs": refs,
    }


def format_context_for_model(context: dict) -> str:
    """将白名单块格式化为简短、可审计的上下文段；不拼接客户端历史原文。"""
    if not context.get("enabled"):
        return ""
    lines = ["以下是平台内已核验就诊记录元数据，仅供参考，不含病历正文："]
    for idx, block in enumerate(context["blocks"], 1):
        parts = [f"{k}={v}" for k, v in block.items() if k in ALLOWED_FIELDS]
        lines.append(f"{idx}. " + "；".join(parts))
    return "\n".join(lines)
