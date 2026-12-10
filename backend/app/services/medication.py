"""用药计划、服药任务、日报与风险事件（M5）。

规则要点（手册 §13）：
- 计划只能由患者本人或持 `FAMILY_MEDICATION_MANAGE` 的家属维护，采用 `version` 乐观锁；
- 每日任务由"已确认计划"的时间生成，提醒三档：到点、+30 分钟、+60 分钟通知家属；
- 只有患者本人能确认服药；未确认保持 `PENDING_CONFIRM`，**不得推断漏服**；
- 日报每天 20:00 生成，只有重要动态才通知家属。
"""

from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import permissions
from app.core.responses import ApiError
from app.core.security import new_id, utcnow
from app.core.timeutil import parse_local_date, today_local
from app.models import (
    DailyReport,
    MedicationItem,
    MedicationPlan,
    MedicationTask,
    Message,
    PatientProfile,
    RiskEvent,
    User,
)
from app.models.medication import (
    PLAN_ACTIVE,
    PLAN_ENDED,
    RISK_ACKED,
    RISK_HIGH,
    RISK_NORMAL,
    TASK_PENDING,
    TASK_TAKEN,
)


def _local_to_utc(local_date: date, hhmm: str) -> datetime:
    hour, minute = (int(part) for part in hhmm.split(":"))
    local = datetime(local_date.year, local_date.month, local_date.day, hour, minute)
    return local - timedelta(hours=8)


def _require_patient_self(db: Session, viewer: User, patient_id: str) -> PatientProfile:
    profile = db.get(PatientProfile, patient_id)
    if profile is None:
        raise ApiError(404, "就诊人档案不存在")
    if profile.self_user_id != viewer.id:
        raise ApiError(403, "仅患者本人可确认服药")
    return profile


def _require_plan_manager(db: Session, viewer: User, patient_id: str) -> None:
    if not permissions.has_permission(
        db, viewer, patient_id, permissions.MEDICATION_MANAGE
    ):
        raise ApiError(403, "无权管理该就诊人的用药计划")


def serialize_item(item: MedicationItem) -> dict:
    return {
        "id": item.id,
        "drugName": item.drug_name,
        "dose": item.dose,
        "unit": item.unit,
        "times": item.times or [],
        "timing": item.timing,
        "instructions": item.instructions,
        "startDate": item.start_date.isoformat() if item.start_date else None,
        "endDate": item.end_date.isoformat() if item.end_date else None,
    }


def serialize_plan(db: Session, plan: MedicationPlan) -> dict:
    items = db.scalars(
        select(MedicationItem).where(MedicationItem.plan_id == plan.id).order_by(MedicationItem.created_at)
    ).all()
    return {
        "id": plan.id,
        "patientId": plan.patient_id,
        "status": plan.status,
        "version": plan.version,
        "sourceType": plan.source_type,
        "sourceRecordId": plan.source_record_id,
        "confirmedBy": plan.confirmed_by,
        "effectiveFrom": plan.effective_from.isoformat() if plan.effective_from else None,
        "effectiveTo": plan.effective_to.isoformat() if plan.effective_to else None,
        "items": [serialize_item(item) for item in items],
    }


def list_plans(db: Session, viewer: User, patient_id: str) -> list[dict]:
    if not permissions.has_permission(db, viewer, patient_id, permissions.HEALTH_VIEW):
        raise ApiError(403, "无权查看该就诊人的用药计划")
    rows = db.scalars(
        select(MedicationPlan)
        .where(MedicationPlan.patient_id == patient_id)
        .order_by(MedicationPlan.created_at.desc())
    ).all()
    return [serialize_plan(db, row) for row in rows]


def create_plan(db: Session, viewer: User, patient_id: str, payload: dict) -> dict:
    _require_plan_manager(db, viewer, patient_id)
    items = payload.get("items")
    if not isinstance(items, list) or not items:
        raise ApiError(422, "请至少添加一种药品")
    for item in items:
        if not str(item.get("drugName") or "").strip():
            raise ApiError(422, "药品名称不能为空")
        times = item.get("times") or []
        if not isinstance(times, list) or any(
            not isinstance(value, str) or len(value) != 5 or value[2] != ":" for value in times
        ):
            raise ApiError(422, "用药时间格式无效，应为 HH:mm")
        if not times:
            raise ApiError(422, "请至少填写一个用药时间")

    plan = MedicationPlan(
        id=new_id("plan"),
        patient_id=patient_id,
        source_record_id=str(payload.get("sourceRecordId") or ""),
        source_type=str(payload.get("sourceType") or "USER_INPUT"),
        status=PLAN_ACTIVE,
        confirmed_by=viewer.id,
        effective_from=parse_local_date(payload["effectiveFrom"])
        if payload.get("effectiveFrom")
        else today_local(),
        effective_to=parse_local_date(payload["effectiveTo"])
        if payload.get("effectiveTo")
        else None,
        created_by=viewer.id,
    )
    db.add(plan)
    db.flush()
    for item in items:
        db.add(
            MedicationItem(
                id=new_id("mitem"),
                plan_id=plan.id,
                drug_name=str(item["drugName"]).strip()[:120],
                dose=str(item.get("dose") or "")[:64],
                unit=str(item.get("unit") or "")[:32],
                times=[str(value) for value in item.get("times") or []],
                timing=str(item.get("timing") or "")[:32],
                instructions=str(item.get("instructions") or "")[:200],
                start_date=parse_local_date(item["startDate"]) if item.get("startDate") else None,
                end_date=parse_local_date(item["endDate"]) if item.get("endDate") else None,
            )
        )
    db.commit()
    return serialize_plan(db, plan)


def update_plan(db: Session, viewer: User, plan_id: str, payload: dict) -> dict:
    plan = db.get(MedicationPlan, plan_id)
    if plan is None:
        raise ApiError(404, "用药计划不存在")
    _require_plan_manager(db, viewer, plan.patient_id)
    expected = int(payload.get("version") or 0)
    if expected != plan.version:
        raise ApiError(409, "计划已被他人修改，请刷新后重试")
    if "status" in payload:
        status = str(payload["status"])
        if status not in (PLAN_ACTIVE, PLAN_ENDED, "PAUSED", "DRAFT"):
            raise ApiError(422, "计划状态无效")
        plan.status = status
    items = payload.get("items")
    if isinstance(items, list):
        for row in db.scalars(select(MedicationItem).where(MedicationItem.plan_id == plan.id)).all():
            db.delete(row)
        db.flush()
        for item in items:
            if not str(item.get("drugName") or "").strip():
                raise ApiError(422, "药品名称不能为空")
            db.add(
                MedicationItem(
                    id=new_id("mitem"),
                    plan_id=plan.id,
                    drug_name=str(item["drugName"]).strip()[:120],
                    dose=str(item.get("dose") or "")[:64],
                    unit=str(item.get("unit") or "")[:32],
                    times=[str(value) for value in item.get("times") or []],
                    timing=str(item.get("timing") or "")[:32],
                    instructions=str(item.get("instructions") or "")[:200],
                    start_date=parse_local_date(item["startDate"]) if item.get("startDate") else None,
                    end_date=parse_local_date(item["endDate"]) if item.get("endDate") else None,
                )
            )
    plan.version += 1
    plan.confirmed_by = viewer.id
    db.commit()
    return serialize_plan(db, plan)


def generate_tasks(db: Session, day: date | None = None) -> int:
    """按已确认计划生成当天任务（幂等：唯一约束 + 先查后插）。"""
    target = day or today_local()
    plans = db.scalars(select(MedicationPlan).where(MedicationPlan.status == PLAN_ACTIVE)).all()
    created = 0
    for plan in plans:
        if plan.effective_from and target < plan.effective_from:
            continue
        if plan.effective_to and target > plan.effective_to:
            continue
        items = db.scalars(select(MedicationItem).where(MedicationItem.plan_id == plan.id)).all()
        for item in items:
            if item.start_date and target < item.start_date:
                continue
            if item.end_date and target > item.end_date:
                continue
            for hhmm in item.times or []:
                scheduled = _local_to_utc(target, hhmm)
                exists = db.scalar(
                    select(MedicationTask.id).where(
                        MedicationTask.item_id == item.id,
                        MedicationTask.scheduled_at == scheduled,
                    )
                )
                if exists:
                    continue
                db.add(
                    MedicationTask(
                        id=new_id("task"),
                        plan_id=plan.id,
                        item_id=item.id,
                        patient_id=plan.patient_id,
                        scheduled_at=scheduled,
                        status=TASK_PENDING,
                    )
                )
                created += 1
    if created:
        db.commit()
    return created


def medication_reminders(db: Session, now=None) -> int:
    """到点提醒 → +30 分钟再提醒 → +60 分钟通知已授权家属。"""
    moment = now or utcnow()
    stage1 = db.scalars(
        select(MedicationTask).where(
            MedicationTask.status == TASK_PENDING,
            MedicationTask.reminder_stage == 0,
            MedicationTask.scheduled_at <= moment,
        )
    ).all()
    touched = 0
    for task in stage1:
        if moment < task.scheduled_at:
            continue
        task.reminder_stage = 1
        _notify_task(db, task, "该服药了", "请按医生确认的用药计划服药，并在小程序中确认。")
        touched += 1
    second = db.scalars(
        select(MedicationTask).where(
            MedicationTask.status == TASK_PENDING,
            MedicationTask.reminder_stage == 1,
            MedicationTask.scheduled_at + timedelta(minutes=30) <= moment,
        )
    ).all()
    for task in second:
        task.reminder_stage = 2
        _notify_task(db, task, "再次提醒：请确认服药", "距离上次提醒已 30 分钟，仍未见确认。")
        touched += 1
    third = db.scalars(
        select(MedicationTask).where(
            MedicationTask.status == TASK_PENDING,
            MedicationTask.reminder_stage == 2,
            MedicationTask.scheduled_at + timedelta(minutes=60) <= moment,
        )
    ).all()
    for task in third:
        task.reminder_stage = 3
        _notify_family(db, task, "老人尚未确认服药", "系统显示尚未确认，不等同于漏服，请及时联系确认。")
        touched += 1
    if touched:
        db.commit()
    return touched


def _notify_task(db: Session, task: MedicationTask, title: str, content: str) -> None:
    profile = db.get(PatientProfile, task.patient_id)
    if profile is None or not profile.self_user_id:
        return
    db.add(
        Message(
            id=new_id("msg"),
            recipient_id=profile.self_user_id,
            title=title,
            content=content,
            target="/pages/medication/index",
        )
    )


def _notify_family(db: Session, task: MedicationTask, title: str, content: str) -> None:
    from app.models import FamilyAuthorization

    rows = db.scalars(
        select(FamilyAuthorization).where(
            FamilyAuthorization.patient_id == task.patient_id,
            FamilyAuthorization.permission_code == permissions.DAILY_REPORT,
            FamilyAuthorization.status == "active",
        )
    ).all()
    for row in rows:
        db.add(
            Message(
                id=new_id("msg"),
                recipient_id=row.grantee_user_id,
                title=title,
                content=content,
                target="/pages/medication/index",
            )
        )


def list_tasks(db: Session, viewer: User, patient_id: str, day: str = "") -> list[dict]:
    if not permissions.has_permission(db, viewer, patient_id, permissions.HEALTH_VIEW):
        raise ApiError(403, "无权查看该就诊人的用药任务")
    target = parse_local_date(day) if day else today_local()
    start = _local_to_utc(target, "00:00")
    end = start + timedelta(days=1)
    rows = db.scalars(
        select(MedicationTask)
        .where(
            MedicationTask.patient_id == patient_id,
            MedicationTask.scheduled_at >= start,
            MedicationTask.scheduled_at < end,
        )
        .order_by(MedicationTask.scheduled_at)
    ).all()
    items = {
        item.id: item
        for item in db.scalars(
            select(MedicationItem).where(MedicationItem.id.in_([row.item_id for row in rows]))
        ).all()
    } if rows else {}
    return [
        {
            "id": row.id,
            "planId": row.plan_id,
            "scheduledAt": (row.scheduled_at + timedelta(hours=8)).strftime("%H:%M"),
            "status": row.status,
            "reminderStage": row.reminder_stage,
            "drugName": items[row.item_id].drug_name if row.item_id in items else "",
            "dose": items[row.item_id].dose if row.item_id in items else "",
            "unit": items[row.item_id].unit if row.item_id in items else "",
            "timing": items[row.item_id].timing if row.item_id in items else "",
            "confirmedAt": row.confirmed_at.isoformat() + "Z" if row.confirmed_at else None,
        }
        for row in rows
    ]


def confirm_taken(db: Session, viewer: User, task_id: str) -> dict:
    task = db.get(MedicationTask, task_id)
    if task is None:
        raise ApiError(404, "用药任务不存在")
    _require_patient_self(db, viewer, task.patient_id)
    if task.status == TASK_TAKEN:
        return {"id": task.id, "status": task.status}
    task.status = TASK_TAKEN
    task.confirmed_by = viewer.id
    task.confirmed_at = utcnow()
    db.commit()
    return {
        "id": task.id,
        "status": task.status,
        "confirmedAt": task.confirmed_at.isoformat() + "Z",
    }


def daily_report_content(db: Session, patient_id: str, day: date) -> tuple[dict, bool]:
    start = _local_to_utc(day, "00:00")
    end = start + timedelta(days=1)
    tasks = db.scalars(
        select(MedicationTask).where(
            MedicationTask.patient_id == patient_id,
            MedicationTask.scheduled_at >= start,
            MedicationTask.scheduled_at < end,
        )
    ).all()
    from app.models import MedicalRecord

    records = db.scalars(
        select(MedicalRecord).where(
            MedicalRecord.patient_id == patient_id,
            MedicalRecord.confirmed_at.is_not(None),
            MedicalRecord.confirmed_at >= start,
            MedicalRecord.confirmed_at < end,
        )
    ).all()
    risks = db.scalars(
        select(RiskEvent).where(
            RiskEvent.patient_id == patient_id,
            RiskEvent.created_at >= start,
            RiskEvent.created_at < end,
        )
    ).all()
    # 用药安排变化算重要动态；普通服药确认只写进日报、不单独通知（手册 §14.2）
    plan_changes = db.scalars(
        select(MedicationPlan).where(
            MedicationPlan.patient_id == patient_id,
            MedicationPlan.updated_at >= start,
            MedicationPlan.updated_at < end,
        )
    ).all()
    taken = [task for task in tasks if task.status == TASK_TAKEN]
    content = {
        "medication": {
            "total": len(tasks),
            "confirmed": len(taken),
            "pending": len(tasks) - len(taken),
        },
        "records": [{"id": row.id, "title": row.title} for row in records],
        "risks": [{"id": row.id, "level": row.level, "message": row.message} for row in risks],
        "planChanges": [{"id": row.id, "version": row.version} for row in plan_changes],
        "summary": "今日暂无新增记录" if not (records or risks or plan_changes or taken) else "",
    }
    important = bool(records or risks or plan_changes)
    return content, important


def generate_daily_reports(db: Session, now=None) -> int:
    moment = now or utcnow()
    local = moment + timedelta(hours=8)
    # 手册 §14.1：固定每天 20:00 生成，未到点不提前生成
    if local.hour < 20:
        return 0
    day = local.date()
    profiles = db.scalars(select(PatientProfile).where(PatientProfile.status == "active")).all()
    created = 0
    for profile in profiles:
        exists = db.scalar(
            select(DailyReport.id).where(
                DailyReport.patient_id == profile.id, DailyReport.report_date == day
            )
        )
        if exists:
            continue
        content, important = daily_report_content(db, profile.id, day)
        report = DailyReport(
            id=new_id("report"),
            patient_id=profile.id,
            report_date=day,
            content_json=content,
            has_important_event=important,
            notified=important,
        )
        db.add(report)
        if important:
            _notify_family_report(db, profile, day, content)
        created += 1
    if created:
        db.commit()
    return created


def _notify_family_report(db: Session, profile: PatientProfile, day: date, content: dict) -> None:
    from app.models import FamilyAuthorization

    rows = db.scalars(
        select(FamilyAuthorization).where(
            FamilyAuthorization.patient_id == profile.id,
            FamilyAuthorization.permission_code == permissions.DAILY_REPORT,
            FamilyAuthorization.status == "active",
        )
    ).all()
    for row in rows:
        db.add(
            Message(
                id=new_id("msg"),
                recipient_id=row.grantee_user_id,
                title=f"{day.isoformat()} 健康日报",
                content="今日有用药、资料或风险动态，请在小程序中查看日报。",
                target="/pages/reports/index",
            )
        )


def list_reports(db: Session, viewer: User, patient_id: str, limit: int = 30) -> list[dict]:
    if not permissions.has_permission(db, viewer, patient_id, permissions.DAILY_REPORT) and not permissions.has_permission(
        db, viewer, patient_id, permissions.HEALTH_VIEW
    ):
        raise ApiError(403, "无权查看该就诊人的健康日报")
    rows = db.scalars(
        select(DailyReport)
        .where(DailyReport.patient_id == patient_id)
        .order_by(DailyReport.report_date.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": row.id,
            "patientId": row.patient_id,
            "reportDate": row.report_date.isoformat(),
            "content": row.content_json,
            "hasImportantEvent": row.has_important_event,
            "generatedAt": row.generated_at.isoformat() + "Z",
        }
        for row in rows
    ]


def list_risk_events(db: Session, viewer: User, patient_id: str) -> list[dict]:
    if not permissions.has_permission(db, viewer, patient_id, permissions.HEALTH_VIEW):
        raise ApiError(403, "无权查看该就诊人的风险提醒")
    rows = db.scalars(
        select(RiskEvent)
        .where(RiskEvent.patient_id == patient_id)
        .order_by(RiskEvent.created_at.desc())
    ).all()
    return [
        {
            "id": row.id,
            "level": row.level,
            "status": row.status,
            "message": row.message,
            "createdAt": row.created_at.isoformat() + "Z",
            "acknowledgedAt": row.acknowledged_at.isoformat() + "Z"
            if row.acknowledged_at
            else None,
        }
        for row in rows
    ]


def ack_risk_event(db: Session, viewer: User, patient_id: str, event_id: str) -> dict:
    if not (
        permissions.has_permission(db, viewer, patient_id, permissions.RISK_NOTICE)
        or permissions.has_permission(db, viewer, patient_id, permissions.HEALTH_VIEW)
    ):
        raise ApiError(403, "无权处理该风险提醒")
    event = db.get(RiskEvent, event_id)
    if event is None or event.patient_id != patient_id:
        raise ApiError(404, "风险提醒不存在")
    event.status = RISK_ACKED
    event.acknowledged_by = viewer.id
    event.acknowledged_at = utcnow()
    db.commit()
    return {"id": event.id, "status": event.status}


def record_risk_event(
    db: Session,
    patient_id: str,
    level: str,
    message: str,
    source_refs: list | None = None,
    rule_id: str = "",
) -> RiskEvent:
    """供规则引擎/专业审核后的规则调用；未审核规则不得自动生成。"""
    if level not in (RISK_NORMAL, RISK_HIGH, "EMERGENCY"):
        raise ApiError(422, "风险等级无效")
    event = RiskEvent(
        id=new_id("risk"),
        patient_id=patient_id,
        rule_id=rule_id,
        level=level,
        message=message[:300],
        source_refs=source_refs or [],
    )
    db.add(event)
    db.commit()
    return event
