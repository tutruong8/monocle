import logging
import os
import time

from apscheduler.schedulers.background import BackgroundScheduler

from app.db import init_db
from app.jobs import enqueue_scheduled_ingests, reclaim_running, work_one

POLL_SECONDS = 2
log = logging.getLogger("monocle.worker")

def init_db_w_retry(tries: int = 5) -> None:
    for attempt in range(1, tries + 1):
        try:
            init_db()
            return
        except Exception as e:
            if attempt == tries:
                raise
            log.warning("init_db failed (%s), retrying in 5 seconds...", type(e).__name__)
            time.sleep(5)

def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    init_db_w_retry()
    requeued = reclaim_running()
    scheduler = BackgroundScheduler(timezone=os.environ.get("TZ", "UTC"))
    scheduler.add_job(enqueue_scheduled_ingests, "cron", hour="*/6", minute = 7, id="scheduled_ingests")
    scheduler.start()
    next_run = scheduler.get_job("scheduled_ingests").next_run_time
    log.info("worker up: %d interrupted job(s) requeued; next scheduled ingest %s", requeued, next_run)

    while True:
        if not work_one():
            time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
    