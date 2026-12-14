import logging
import os
import time

from apscheduler.schedulers.background import BackgroundScheduler

from app.db import init_db
from app.jobs import enqueue_scheduled_ingests, enqueue_reports, reclaim_running, work_one

from datetime import datetime
from zoneinfo import ZoneInfo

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
    late = 4 * 3600  # if the computer was asleep at 8:00, still send when it wakes, up to 4 hours late
    scheduler.add_job(enqueue_reports, "cron", args=["daily"], hour=8, minute=0, id="daily_digest", misfire_grace_time=late)
    scheduler.add_job(enqueue_reports, "cron", args=["weekly"], day_of_week="sun", hour=18, minute=0, id="weekly_report",
                      misfire_grace_time=late)
    scheduler.start()
    enqueue_scheduled_ingests()  # catch up on postings from while the computer was off; ETags make it cheap if nothing changed
    if datetime.now(ZoneInfo(os.environ.get("TZ", "UTC"))).hour >= 8:
        enqueue_reports("daily")  # queued after the ingests, and jobs run oldest first, so today's digest includes what they find
    if datetime.now(ZoneInfo(os.environ.get("TZ", "UTC"))).weekday() == 6 and datetime.now(ZoneInfo(os.environ.get("TZ", "UTC"))).hour >= 18:
        enqueue_reports("weekly")  # started Sunday after 18:00: this week's report now; a no-op if it went out
    next_run = scheduler.get_job("scheduled_ingests").next_run_time
    log.info("worker up: %d interrupted job(s) requeued; next scheduled ingest %s; next digest %s",
             requeued, next_run, scheduler.get_job("daily_digest").next_run_time)

    while True:
        if not work_one():
            time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
    