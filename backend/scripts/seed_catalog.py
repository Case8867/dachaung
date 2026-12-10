"""把 data/directory.json 导入数据库目录（幂等，可重复执行）。

用法（backend 目录）：.venv/Scripts/python.exe scripts/seed_catalog.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import SessionLocal, init_db  # noqa: E402
from app.services.catalog_seed import import_directory, load_directory  # noqa: E402


def main() -> None:
    init_db()
    with SessionLocal() as db:
        counts = import_directory(db, load_directory())
    print(
        "目录已导入："
        f"城市 {counts['cities']} 个、医院 {counts['hospitals']} 家、"
        f"医生 {counts['doctors']} 位、陪诊师 {counts['guides']} 位"
    )


if __name__ == "__main__":
    main()
