"""数据库完整性检查（M7.2）。

    backend\\.venv\\Scripts\\python.exe tools\\check-data-integrity.py [--url URL]

只检查跨表关联与金额口径；规则定义在 `app/core/integrity.py`。
退出码 1 表示存在硬问题（警告不算失败）。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.core.integrity import WARNING_CHECKS, run_checks  # noqa: E402


def build_engine(url: str):
    kwargs: dict = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url:
            kwargs["poolclass"] = StaticPool
    return create_engine(url, **kwargs)


def main() -> int:
    parser = argparse.ArgumentParser(description="数据库完整性检查")
    parser.add_argument("--url", default="", help="默认读 DATABASE_URL")
    args = parser.parse_args()

    url = args.url
    if not url:
        from app.core.config import get_settings

        url = get_settings().database_url
    if url.startswith("sqlite:///") and not Path(url.split("sqlite:///", 1)[1]).is_absolute():
        url = "sqlite:///" + str((ROOT / "backend" / url.split("sqlite:///", 1)[1]).resolve())

    engine = build_engine(url)
    try:
        with engine.begin() as conn:
            raw = run_checks(conn)
    finally:
        engine.dispose()

    problems = {k: v for k, v in raw.items() if k not in WARNING_CHECKS}
    warnings = {k: v for k, v in raw.items() if k in WARNING_CHECKS}
    print(
        json.dumps(
            {"database": url.split("?", 1)[0], "problems": problems, "warnings": warnings},
            indent=2,
            ensure_ascii=False,
        )
    )
    if problems:
        print(f"发现 {len(problems)} 类完整性问题", file=sys.stderr)
        return 1
    print("完整性检查通过" + (f"（{len(warnings)} 类警告）" if warnings else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
