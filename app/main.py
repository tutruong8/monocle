from contextlib import asynccontextmanager
from enum import Enum  

import httpx
from fastapi import Depends, FastAPI, HTTPException
from sqlmodel import Session, col, select

from app.db import get_session, init_db
from app.ingest import run_ingest, last_etag
from app.models import Posting, Run
from app.sources.http import SourceNotFoundError
from app.sources.simplify import fetch_simplify
from app.auth import current_user
from app.routes import auth, jobs, llm, me
from app.sources.boards import BOARD_FETCHERS

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(title="Monocle", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(jobs.router)
app.include_router(llm.router)
app.include_router(me.router)
LOGGED_IN = [Depends(current_user)]

class Ats(str, Enum):
    greenhouse = "greenhouse"
    ashby = "ashby"
    lever = "lever"

class Level(str, Enum):
    new_grad = "new_grad"
    intern = "intern"

def _ingest(session: Session, source: str, fetch) -> Run:
    try:
        return run_ingest(session, source, fetch)
    except SourceNotFoundError:
        raise HTTPException(status_code=404, detail=f"Source {source!r} not found")
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Source {source!r} failed to respond: {e}")


@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/admin/ingest/simplify/{level}", response_model=Run, dependencies=LOGGED_IN)
def ingest_simplify(level: Level, session: Session = Depends(get_session)):
    return _ingest(session, f"simplify_{level.value}", lambda: fetch_simplify(level.value, last_etag(session, source=f"simplify_{level.value}")))

@app.post("/admin/ingest/{ats}/{board}", response_model=Run, dependencies=LOGGED_IN)
def ingest_board(ats: Ats, board: str, session: Session = Depends(get_session)):
    fetch = BOARD_FETCHERS.get(ats.value)
    return _ingest(session, f"{ats.value}_{board}", lambda: fetch(board))

@app.get("/runs", response_model=list[Run], dependencies=LOGGED_IN)
def list_runs(limit: int = 20, session: Session = Depends(get_session)):
    query = select(Run).order_by(col(Run.started_at).desc()).limit(limit)
    return session.exec(query).all()

@app.get("/postings", response_model=list[Posting], dependencies=LOGGED_IN)
def list_postings(limit: int = 50, level: Level | None = None, include_closed: bool = False, session: Session = Depends(get_session)):
    query = select(Posting)
    if level:
        query = query.where(col(Posting.level) == level.value)
    if not include_closed:
        query = query.where(col(Posting.closed_at).is_(None))
    return session.exec(query.order_by(col(Posting.first_seen_at).desc()).limit(limit)).all()