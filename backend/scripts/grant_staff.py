"""给账号设置平台员工岗位（受控运维入口）。

    .venv/Scripts/python.exe scripts/grant_staff.py <user_id> --role support
    .venv/Scripts/python.exe scripts/grant_staff.py <user_id> --role none   # 撤销
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import SessionLocal  # noqa: E402
from app.models import User  # noqa: E402
from app.models.admin import STAFF_ROLES  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="设置平台员工岗位")
    parser.add_argument("user_id")
    parser.add_argument("--role", required=True, choices=[*STAFF_ROLES, "none"])
    args = parser.parse_args()

    with SessionLocal() as db:
        user = db.get(User, args.user_id)
        if user is None:
            raise SystemExit("账号不存在")
        user.staff_role = "" if args.role == "none" else args.role
        db.commit()
        print(f"账号 {user.id} 岗位：{user.staff_role or '（无）'}")


if __name__ == "__main__":
    main()
