"""医院目录后台接口（手册 §6、§16）。所有写操作写审计。"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.database import get_db
from app.core.deps import require_staff
from app.core.responses import ok
from app.models import User
from app.models.admin import STAFF_ADMIN, STAFF_OPERATOR
from app.services import admin_directory as directory_service

router = APIRouter(tags=["admin-directory"])

ADMINS = (STAFF_ADMIN, STAFF_OPERATOR)


@router.get("/admin/cities")
def get_cities(
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*ADMINS)),
) -> dict:
    return ok(directory_service.list_all_cities(db))


@router.post("/admin/cities")
def post_city(
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*ADMINS)),
) -> dict:
    city = directory_service.create_city(db, payload)
    write_audit(db, user, "city.create", "city", city["id"], purpose="新增城市")
    db.commit()
    return ok(city)


@router.put("/admin/cities/{city_id}")
def put_city(
    city_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*ADMINS)),
) -> dict:
    city = directory_service.update_city(db, city_id, payload)
    write_audit(db, user, "city.update", "city", city_id, purpose="修改城市")
    db.commit()
    return ok(city)


@router.get("/admin/hospitals")
def get_hospitals(
    city: str = Query(default="", max_length=60),
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*ADMINS)),
) -> dict:
    return ok(directory_service.list_all_hospitals(db, city))


@router.get("/admin/hospitals/{hospital_id}")
def get_hospital(
    hospital_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*ADMINS)),
) -> dict:
    return ok(directory_service.get_hospital_detail(db, hospital_id))


@router.post("/admin/hospitals")
def post_hospital(
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*ADMINS)),
) -> dict:
    hospital = directory_service.create_hospital(db, user, payload)
    write_audit(
        db, user, "hospital.create", "hospital", hospital["id"], purpose="新增医院"
    )
    db.commit()
    return ok(hospital)


@router.put("/admin/hospitals/{hospital_id}")
def put_hospital(
    hospital_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*ADMINS)),
) -> dict:
    hospital = directory_service.update_hospital(db, user, hospital_id, payload)
    write_audit(
        db,
        user,
        "hospital.update",
        "hospital",
        hospital_id,
        purpose=str(payload.get("reason") or "修改医院信息"),
        detail={"status": hospital["status"], "verified": bool(payload.get("verified"))},
    )
    db.commit()
    return ok(hospital)


@router.post("/admin/hospitals/{hospital_id}/branches")
def post_branch(
    hospital_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*ADMINS)),
) -> dict:
    branch = directory_service.create_branch(db, hospital_id, payload)
    write_audit(db, user, "branch.create", "branch", branch["id"], purpose="新增院区")
    db.commit()
    return ok(branch)


@router.put("/admin/branches/{branch_id}")
def put_branch(
    branch_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*ADMINS)),
) -> dict:
    branch = directory_service.update_branch(db, branch_id, payload)
    write_audit(db, user, "branch.update", "branch", branch_id, purpose="修改院区")
    db.commit()
    return ok(branch)


@router.post("/admin/branches/{branch_id}/departments")
def post_department(
    branch_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*ADMINS)),
) -> dict:
    department = directory_service.add_department(db, branch_id, payload)
    write_audit(
        db, user, "department.create", "department", department["id"], purpose="新增科室"
    )
    db.commit()
    return ok(department)


@router.delete("/admin/departments/{department_id}")
def delete_department(
    department_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*ADMINS)),
) -> dict:
    result = directory_service.delete_department(db, department_id)
    write_audit(db, user, "department.delete", "department", department_id, purpose="删除科室")
    db.commit()
    return ok(result)


@router.post("/admin/branches/{branch_id}/booking-channels")
def post_channel(
    branch_id: str,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*ADMINS)),
) -> dict:
    channel = directory_service.add_channel(db, branch_id, user, payload)
    write_audit(db, user, "channel.create", "channel", channel["id"], purpose="新增挂号渠道")
    db.commit()
    return ok(channel)


@router.delete("/admin/booking-channels/{channel_id}")
def delete_channel(
    channel_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_staff(*ADMINS)),
) -> dict:
    result = directory_service.delete_channel(db, channel_id)
    write_audit(db, user, "channel.delete", "channel", channel_id, purpose="删除挂号渠道")
    db.commit()
    return ok(result)
