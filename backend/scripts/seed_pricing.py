"""把套餐价格与抽成比例写进数据库（运营/开发用，幂等）。

价格属于【待配置】项：本脚本要求显式传值，不在代码里写死任何商业数字。

    .venv/Scripts/python.exe scripts/seed_pricing.py --normal 199 --full 399 --commission 12

单位：元；抽成按百分比（12 = 12%）。重复执行会生成新的价格版本，历史订单不受影响。
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import SessionLocal, init_db  # noqa: E402
from app.core.money import yuan_to_cents  # noqa: E402
from app.services.pricing import ensure_packages, set_commission, set_price  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="写入套餐价格与平台抽成")
    parser.add_argument("--normal", type=str, help="普通门诊陪诊价格（元）")
    parser.add_argument("--full", type=str, help="全程陪诊价格（元）")
    parser.add_argument("--commission", type=str, help="平台抽成百分比，例如 12")
    args = parser.parse_args()

    init_db()
    with SessionLocal() as db:
        ensure_packages(db)
        if args.normal:
            version = set_price(db, "normal", yuan_to_cents(args.normal))
            print(f"普通门诊陪诊 v{version.version}：{version.price_cents} 分")
        if args.full:
            version = set_price(db, "full", yuan_to_cents(args.full))
            print(f"全程陪诊 v{version.version}：{version.price_cents} 分")
        if args.commission:
            rate_bp = int(round(float(args.commission) * 100))
            rule = set_commission(db, rate_bp)
            print(f"平台抽成：{rule.rate_bp / 100:.2f}%")
        if not any((args.normal, args.full, args.commission)):
            print("未传入任何参数，仅确保套餐定义存在")


if __name__ == "__main__":
    main()
