import logging
from datetime import timedelta

from sqlalchemy import update
from sqlmodel import Session, col, select

from app.db import engine
from app.ingest import run_ingest, last_etag
from app.models import Job, Run, WatchlistItem, utc_now
from app.sources.boards import BOARD_FETCHERS
from app.sources.http import SourceNotFoundError
from app.sources.simplify import fetch_simplify
from app.llm import extract_pending
from app.matches import refresh_matches
from app.reports.digest import send_daily_digests
from app.reports.weekly_pdf import send_weekly_reports


log = logging.getLogger("monocle.jobs")
MAX_ATTEMPTS = 3
RETRY_DELAY = [timedelta(minutes=1), timedelta(minutes=5)]

def enqueue_board(session: Session, ats: str, board: str) -> Job:
    return _enqueue(session, "ingest_board", f"{ats}_{board}", {"ats": ats, "board": board})

def enqueue_simplify(session: Session, level: str) -> Job:
    return _enqueue(session, "ingest_simplify", f"simplify_{level}", {"level": level})

def enqueue_extract(session: Session, source: str) -> Job:
    return _enqueue(session, "extract_source", f"extract_{source}", {"source": source})

#For the scheduler, queue daly and weekly reports. Safe to call twice
def enqueue_reports(kind: str) -> int:
    with Session(engine) as session:
        return _enqueue(session, f"send_{kind}", f"report_{kind}", {}).id

def _enqueue(session: Session, kind: str, source: str, payload: dict) -> Job:
    waiting = select(Job).where(Job.source == source, col(Job.status).in_(["queued", "running"]))
    existing = session.exec(waiting).first()
    if existing:
        log.info("Job %s already exists, skipping enqueue", existing.id)
        return existing
    job = Job(kind=kind, source=source, payload=payload)
    session.add(job)
    session.commit()
    session.refresh(job)
    return job

def enqueue_scheduled_ingests() -> list[int]:
    with Session(engine) as session:
        jobs = [enqueue_simplify(session, level) for level in ["new_grad", "intern"]]
        boards = session.exec(select(WatchlistItem.ats, WatchlistItem.board).distinct()).all()
        jobs += [enqueue_board(session, ats, board) for ats, board in boards]
        log.info("Enqueued %d jobs", len(jobs))
        return [job.id for job in jobs]


def claim_next(session: Session) -> Job | None:
    query = (select(Job).where(Job.status == "queued", col(Job.run_after) <= utc_now()).order_by(col(Job.id))).with_for_update(skip_locked=True).limit(1)
    job = session.exec(query).first()
    if job is None: 
        return None
    job.status = "running"
    job.attempts += 1
    job.started_at = utc_now()
    session.add(job)
    session.commit()
    session.refresh(job)
    log.info("Claimed job %s", job.id)
    return job

def _execute(session: Session, job: Job) -> Run:
    if job.kind == "ingest_board":
        ats, board = job.payload["ats"], job.payload["board"]
        fetch = BOARD_FETCHERS[ats]
        run = run_ingest(session, job.source, lambda: fetch(board))
        enqueue_extract(session, job.source)  # boards have descriptions, so read them next
        return run
    if job.kind == "ingest_simplify":
        level = job.payload["level"]
        run = run_ingest(session, job.source, lambda: fetch_simplify(level, last_etag(session, job.source)))
        if not run.counts.get("unchanged"):
            refresh_matches(session, source=job.source)  # new postings get a verdict for every user
        return run
    if job.kind == "extract_source":
        run = Run(source=job.source)  # extract_greenhouse_imc: its counts show the cache hits
        run.counts = extract_pending(session, job.payload["source"])
        run.counts["matched"] = refresh_matches(session, source=job.payload["source"])  # facts are in: run the rules
        run.ok, run.finished_at = True, utc_now()
        session.add(run)
        session.commit()
        return run
    if job.kind in ("send_daily", "send_weekly"):
        run = Run(source=job.source) #report_daily: its count shows how many emails were sent
        run.counts = send_daily_digests(session) if job.kind == "send_daily" else send_weekly_reports(session)
        run.ok, run.finished_at = True, utc_now()
        session.add(run)
        session.commit()
        return run
    raise ValueError(f"Unknown job kind {job.kind!r}")

def work_one() -> bool:
    with Session(engine) as session:
        job = claim_next(session)
        if job is None:
            return False
        try:
            run = _execute(session, job)
            job.status, job.run_id, job.error = "done", run.id if run else None, None
            log.info("Job %s done", job.id)
        except SourceNotFoundError as e:
            job.status, job.error = "failed", str(e)
            log.warning("Job %s failed: %s", job.id, e)
        except Exception as e:
            session.rollback()
            job.error = f"{type(e).__name__}: {e}"[:500]
            if job.attempts < MAX_ATTEMPTS:
                job.status = "queued"
                delay = RETRY_DELAY[min(job.attempts - 1, len(RETRY_DELAY) - 1)]
                job.run_after = utc_now() + delay
                log.warning("Job %s failed, will retry after %s: %s", job.id, delay, e)
            else:
                job.status = "failed"
                log.error("Job %s failed permanently: %s", job.id, e)
        if job.status in ("done", "failed"):
            job.finished_at = utc_now()
        session.add(job)
        session.commit()
        log.info("job %s %s: %s (attempt %d)%s", job.id, job.source, job.status, job.attempts,
                 f" - {job.error}" if job.error else "")
    return True

def reclaim_running() -> int:
    with Session(engine) as session:
        result = session.exec(update(Job).where(col(Job.status) == "running").values(status="queued", run_after=utc_now()))
        session.commit()
        return result.rowcount