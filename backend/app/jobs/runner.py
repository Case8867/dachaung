"""任务进程入口：python -m app.jobs.runner [--once]

- MySQL 下用 `GET_LOCK` 保证多实例只有一个在跑；
- 任何任务失败都会记录（`-1` + 异常堆栈），不再静默；
- 数据库连接异常时退避重试，进程不退出（由容器重启策略兜底）。
"""

import argparse
import logging
import time

from app.core.config import get_settings
from app.core.database import init_db
from app.core.locks import job_lock
from app.jobs import failed_tasks, run_once

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("jobs")


def run_tick() -> dict[str, int]:
    with job_lock() as acquired:
        if not acquired:
            logger.info("another jobs instance holds the lock, skip this tick")
            return {}
        result = run_once()
    if failed_tasks(result):
        logger.error("tick finished with failures: %s (result=%s)", failed_tasks(result), result)
    elif any(value > 0 for value in result.values()):
        logger.info("tick: %s", result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="安程医伴定时任务进程")
    parser.add_argument("--once", action="store_true", help="只执行一轮后退出")
    args = parser.parse_args()

    settings = get_settings()
    init_db()
    if args.once:
        run_tick()
        return

    interval = max(5, settings.job_tick_seconds)
    logger.info(
        "job runner started, tick=%ss, db=%s",
        interval,
        settings.database_url.split(":", 1)[0],
    )
    backoff = interval
    while True:
        try:
            run_tick()
            backoff = interval
        except Exception:  # 数据库/网络异常：记录后按退避重试，进程不退出
            logger.exception("tick crashed, retry in %ss", backoff)
            time.sleep(backoff)
            backoff = min(backoff * 2, 300)
            continue
        time.sleep(interval)


if __name__ == "__main__":
    main()
