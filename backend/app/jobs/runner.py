"""任务进程入口：python -m app.jobs.runner"""

import logging
import time

from app.core.config import get_settings
from app.core.database import init_db
from app.jobs import run_once

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("jobs")


def main() -> None:
    settings = get_settings()
    init_db()
    interval = max(5, settings.job_tick_seconds)
    logger.info("job runner started, tick=%ss", interval)
    while True:
        try:
            result = run_once()
            if any(value > 0 for value in result.values()):
                logger.info("tick: %s", result)
        except Exception:  # 进程不因单次失败退出
            logger.exception("tick failed")
        time.sleep(interval)


if __name__ == "__main__":
    main()
