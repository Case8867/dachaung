import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import SessionLocal, init_db  # noqa: E402
from app.models import Base  # noqa: E402,F401
from app.services.catalog_seed import ensure_seeded  # noqa: E402
from app.services.pricing import ensure_packages  # noqa: E402


def main() -> None:
    init_db()
    with SessionLocal() as db:
        seeded = ensure_seeded(db)
        ensure_packages(db)
    print("数据库表已就绪：" + ", ".join(sorted(Base.metadata.tables)))
    print("目录数据：" + ("已从 directory.json 导入" if seeded else "已存在，跳过导入"))
    print("套餐定义已就绪；价格请用 scripts/seed_pricing.py 配置（未配置时不可下单）")


if __name__ == "__main__":
    main()
