"""陪诊师审核（受控运维入口）。

目录已改为读数据库，因此一次审核要同时落三处：
`users.review_status`（能否登录陪诊师工作台）、`guides.review_status`
（能否进入抢单广场）、`guide_hospitals`（服务医院范围）。

用法（backend 目录）：
    .venv/Scripts/python.exe scripts/approve_guide.py <user_id> --status approved \
        --city 北京市 --hospital hospital_pumch_bj --hospital hospital_tongren_bj \
        --area 东城区、西城区 --experience "8 年陪诊经验"
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import SessionLocal  # noqa: E402
from app.core.security import new_id, utcnow  # noqa: E402
from app.models import Guide, GuideHospital, Hospital, User  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="审核陪诊师账号（受控运维入口）")
    parser.add_argument("user_id", help="已注册陪诊师的账号 ID")
    parser.add_argument("--status", default="approved", choices=["approved", "rejected", "pending"])
    parser.add_argument("--name", default="", help="对外显示名称，默认取账号姓名")
    parser.add_argument("--city", default="", help="服务城市，例如 北京市")
    parser.add_argument("--area", default="", help="服务区域描述")
    parser.add_argument("--experience", default="", help="陪诊经历描述")
    parser.add_argument(
        "--hospital",
        action="append",
        default=[],
        help="可服务医院 ID，可重复传入",
    )
    args = parser.parse_args()

    with SessionLocal() as db:
        user = db.get(User, args.user_id)
        if not user or user.role != "guide":
            raise SystemExit("未找到陪诊师账号")
        if args.status == "approved":
            if not args.city:
                raise SystemExit("通过审核前必须指定 --city")
            if not args.hospital:
                raise SystemExit("通过审核前必须指定至少一个 --hospital")

        guide = db.query(Guide).filter(Guide.user_id == user.id).first()
        if not guide:
            guide = Guide(id=new_id("guide"), user_id=user.id, name=user.name, city=args.city)
            db.add(guide)
        guide.review_status = args.status
        guide.service_status = "available" if args.status == "approved" else "paused"
        for key, value in (
            ("name", args.name),
            ("city", args.city),
            ("area", args.area),
            ("experience", args.experience),
        ):
            if value:
                setattr(guide, key, value)
        if args.hospital:
            guide.hospital_ids = list(dict.fromkeys(args.hospital))
        guide.updated_at = utcnow()
        db.flush()

        user.review_status = args.status
        user.guide_id = guide.id

        for hospital_id in guide.hospital_ids or []:
            if db.get(Hospital, hospital_id) is None:
                raise SystemExit(f"医院不存在：{hospital_id}")
            exists = (
                db.query(GuideHospital)
                .filter(
                    GuideHospital.guide_id == guide.id,
                    GuideHospital.hospital_id == hospital_id,
                )
                .first()
            )
            if not exists:
                db.add(GuideHospital(guide_id=guide.id, hospital_id=hospital_id))

        db.commit()
        print(f"陪诊师 {user.id} 审核状态：{args.status}")
        print(f"服务医院：{'、'.join(guide.hospital_ids or []) or '未设置'}")


if __name__ == "__main__":
    main()
