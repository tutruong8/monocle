import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import case, func
from sqlmodel import select

from app.auth import current_user
from app.db import SessionDep
from app.jobs import enqueue_extract
from app.llm import PostingFacts, clean_text, get_facts, get_llm
from app.models import Extraction, LlmCall, Posting

router = APIRouter(tags=["llm"], dependencies=[Depends(current_user)])

class ExtractIn(BaseModel):
    text: str = Field(min_length=20, max_length=20_000)

#AI job: on any text you paste: posting in, validated facts out. Repeats from cache
@router.post("/extract", response_model=PostingFacts)
def extract(data: ExtractIn, response: Response, session: SessionDep):
    try:
        _, facts, hit = get_facts(session, get_llm(), clean_text(data.text))
    except httpx.HTTPError as e:
        raise HTTPException(status_code=503, detail=f"Model cannot be reached: {e}")
    if facts is None:
        raise HTTPException(status_code=502, detail="Model did not return valid facts after 2 attempts, check GET /admin/llm/calls for details")
    response.headers["X-Cache"] = "hit" if hit else "miss"
    return facts

@router.get("/postings/{posting_id}/facts")
def posting_facts(posting_id: int, session: SessionDep):
    posting = session.get(Posting, posting_id)
    if posting is None:
        raise HTTPException(status_code=404, detail="There is no such posting")
    extraction = session.get(Extraction, posting.content_hash) if posting.content_hash else None
    return {"posting_id": posting.id, "title": posting.title, "status": posting.extract_status, "facts": extraction.facts if extraction else None}

@router.post("/admin/extract/{source}", status_code=202)
def extract_source(source: str, session: SessionDep):
    return {"job_id": enqueue_extract(session, source).id}

#Cost log, totalled per model
@router.get("/admin/llm/costs")
def llm_costs(session: SessionDep):
    rows = session.exec(
        select(
            LlmCall.model,
            func.count().label("calls"),
            func.sum(case((LlmCall.ok, 1), else_=0)).label("ok"),
            func.sum(LlmCall.input_tokens).label("input_tokens"),
            func.sum(LlmCall.output_tokens).label("output_tokens"),
            func.sum(LlmCall.cost_usd).label("cost_usd"),
            func.avg(LlmCall.latency_ms).label("avg_latency_ms"),
        ).group_by(LlmCall.model)
    ).all()
    return [
        {
            "models": r.model,
            "calls": r.calls,
            "ok": r.ok,
            "failed": r.calls - r.ok,
            "input_tokens": r.input_tokens,
            "output_tokens": r.output_tokens,
            "cost_usd": round(r.cost_usd, 6),
            "avg_latency_ms": round(r.avg_latency_ms)
        } for r in rows
    ]

@router.get("/admin/llm/calls", response_model=list[LlmCall])
def llm_calls(session: SessionDep, limit: int = 20):
    return session.exec(select(LlmCall).order_by(LlmCall.id.desc()).limit(limit)).all()