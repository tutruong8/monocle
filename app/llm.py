"""AI's job is to read a job posting, fill in a form of facts. Code decides what they mean"""
import hashlib
import html
import json
import logging
import os
import re
import time
from dataclasses import dataclass
from datetime import date
from typing import Literal

import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, select

from app.models import Extraction, LlmCall, Posting

log = logging.getLogger("monocle.llm")
EXTRACTOR_VERSION = "v3" #bump when prompt or PostingFacts changes
MAX_CHARS = 6000
PRICE_IN_PER_MTOK = float(os.environ.get("LMM_PRICE_IN_PER_MTOK", "0"))
PRPRICE_OUT_PER_MTOK = float(os.environ.get("LMM_PRICE_OUT_PER_MTOK", "0"))
SENIOR_TITLE = re.compile(r"\b(senior|sr|staff|principal|lead|manager|director|head|vp|architect|ii|iii|iv)\b", re.I)
REMOTE_WORDS = [("hybrid", r"\bhybrid\b"), ("remote", r"\bremote\b"), ("onsite", r"\bon-?site\b|\bin[- ]office\b")]

class PostingFacts(BaseModel):
    level: Literal["intern", "new_grad", "entry", "mid", "senior", "unknown"]
    min_years_experience: int | None = Field(default=None, ge=0, le=15)
    degrees_accepted: list[Literal["bachelors", "masters", "phd"]] = Field(default_factory=list)
    grad_window_start: date | None = None
    grad_window_end: date | None = None
    must_return_to_school: bool = False
    clearance_required: bool = False
    remote: Literal["remote", "hybrid", "onsite", "unknown"] = "unknown"
    locations: list[str] = Field(default_factory=list, max_length=10)
    stack: list[str] = Field(default_factory=list, max_length=15)
    role: Literal["software", "data", "hardware", "product", "finance", "other"] = "other"

    @model_validator(mode="after")
    def window_in_order(self):
        if self.grad_window_start and self.grad_window_end and self.grad_window_start > self.grad_window_end:
            raise ValueError("grad_window_start must be before grad_window_end")
        return self

    @field_validator("locations", "stack")
    @classmethod
    def drop_placeholders(cls, items: list[str]) -> list[str]:
        """A small model sometimes writes "unknown" inside a list; an empty list is the honest answer."""
        return [x for x in items if x.strip().lower() not in {"unknown", "n/a", "none", "null", ""}]

SYSTEM_PROMPT = """You are a assistant that reads only 1 job posting and fills in the facts about who can apply for the job.
Reply with only a JSON object with the following fields:
- level: intern, new_grad, entry, mid, senior, unknown
- min_years_experience: smallest number of years of experience required(NOT "preferred"), or null if not specified
- degrees_accepted: list of degrees accepted, any of bachelors, masters, phd. If not specified, return empty list.
- grad_window_start / grad_window_end: if the posting specifies a graduation window, return the start and end dates in YYYY-MM-DD format. Otherwise, return null for both.
- must_return_to_school: true if the posting specifies that the applicant must return to school after the internship, false otherwise
- clearance_required: true if the posting specifies that a security clearance is required
- remote: "hybrid" if the posting says hybrid, "remote" if remote, "onsite" if on-site or in-office; otherwise "unknown".
- locations: city or region named, named, e.g. "Hybrid in Chicago" -> ["Chicago"].
- stack: programming languages, frameworks and technical tools only, copied exactly as written.
- role: the role of the position, e.g. "software", "data", "hardware", "product", "finance", or "other".
Never guess: when the posting doesn't say, use null, false or "unknown" for single values, and an empty list [] for lists.
Do not include any comments or explanations."""

#Greenhouse sends GTML w escaped entities (&lt;p%gt;): unescape, strip tags, squeeze spaces
def clean_text(raw: str | None) -> str:
    if not raw:
        return ""
    text = BeautifulSoup(html.unescape(raw), "html.parser").get_text(" ")
    return re.sub(r"\s+", " ", text).strip()[:MAX_CHARS]

def content_key(text: str) -> str:
    return hashlib.sha256(f"{EXTRACTOR_VERSION}:{text}".encode("utf-8")).hexdigest()

@dataclass
class Reply:
    content: str
    input_tokens: int
    output_tokens: int

#Model running on your own machine through Ollama: $0 per call
class OllamaLLM:
    def __init__(self, url: str, model: str):
        self.url, self.model = url.rstrip("/"), model
        self.name = f"ollama/{model}"

    def chat(self, messages: list[dict]) -> Reply:
        response = httpx.post(
            f"{self.url}/api/chat",
            json={
                "model": self.model,
                "messages": messages,
                "stream": False,
                "format": PostingFacts.model_json_schema(), #Ollama constrains output to this shape
                "options": {"temperature": 0},
            },
            timeout=180, #Smol model on CPU can take abit
        )
        response.raise_for_status()
        data = response.json()
        return Reply(
            data["message"]["content"],
            data.get("prompt_eval_count", 0),
            data.get("eval_count", 0)
        )

#No model at all: few regexes. For testing and stranger's first docker compose up
class FakeLLM:
    name = "fake"

    def chat(self, messages: list[dict]) -> Reply:
        text = messages[1]["content"].lower()

        years = [int(n) for n in re.findall(r"(\d{1,2})\+?\s*(?:years|yrs)", text)]
        level = ("intern" if "intern" in text else "new_grad" if re.search(r"new grad|recent graduate", text) else "senior" if "senior" in text else "unknown")
        facts = {
            "level": level,
            "min_years_experience": min(years) if years else None,
            "degrees_accepted": [d for d, word in [("bachelors", "bachelor"), ("masters", "master"), ("phd", "phd")] if word in text],
            "must_return_to_school": bool(re.search(r"return(ing)? to school", text)),
            "clearance_required": "clearance" in text,
            "remote": next((w for w in ["remote", "hybrid", "onsite"] if w in text), "unknown"),
            "stack": [t for t in ["python", "java", "javascript", "typescript", "c++", "c#", "go", "ruby", "php", "rust", "react", "sql", "aws", "kubernetes"] if re.search(rf"(?<!\w){re.escape(t)}(?!\w)", text)],
        }
        return Reply(json.dumps(facts), len(text) // 4, 60)

def get_llm():
    if os.environ.get("LLM_PROVIDER", "fake") == "ollama":
        return OllamaLLM(os.environ.get("OLLAMA_URL", "http://ollama:11434"), os.environ.get("LLM_MODEL", "qwen2.5:3b"))
    return FakeLLM()

def _log_call(session: Session, llm, posting_id, reply: Reply | None, started: float, ok: bool, error: str | None):
    tokens_in, tokens_out = reply.input_tokens if reply else 0, reply.output_tokens if reply else 0
    session.add(LlmCall(
        posting_id=posting_id,
        model=llm.name,
        input_tokens=tokens_in,
        output_tokens=tokens_out,
        latency_ms=int((time.perf_counter() - started) * 1000),
        cost_usd=(tokens_in * PRICE_IN_PER_MTOK + tokens_out * PRPRICE_OUT_PER_MTOK) / 1_000_000,
        ok=ok,
        error=error
    ))
    session.commit()

#Code backstop for what a smol model misses: If "unknown" for remote role, look for words
def fill_gaps(facts: PostingFacts, text: str) -> PostingFacts:
    if facts.remote == "unknown":
        for value, pattern in REMOTE_WORDS:
            if re.search(pattern, text, re.I):
                facts.remote = value
                break
    return facts

#Ask once; if answer is invalid, show model the error and ask again. Every call is logged. Return none if both attempts fail; network errors are raised to caller.
def ask_llm(session: Session, llm, text: str, posting_id: int | None = None) -> PostingFacts | None:
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": text}]
    for _ in range(2):
        started, reply = time.perf_counter(), None
        try:
            reply = llm.chat(messages)
            facts = PostingFacts.model_validate_json(reply.content)
        except ValidationError as e:
            problem = e.errors()[0]
            error = f"Invalid response: {problem['msg']} at {problem['loc']}"
            _log_call(session, llm, posting_id, reply, started, ok=False, error=error)
            messages += [{"role": "assistant", "content": reply.content if reply else ""}, {"role": "user", "content": f"Your previous response was invalid: {error}. Please try again and only respond with a valid JSON object."}]
            continue
        except httpx.HTTPError as e:
            _log_call(session, llm, posting_id, None, started, ok=False, error=f"{type(e).__name__}: {e}"[:500])
            raise
        _log_call(session, llm, posting_id, reply, started, ok=True, error=None)
        return fill_gaps(facts, text)
    return None

#Cache in front of the model: return (cache key, facts or None, whether it was a cache it). Same text, under same EXTRACTOR_VERSION and model, goes to model once.
def get_facts(session: Session, llm, text:str, posting_id: int | None = None) -> tuple[str, PostingFacts | None, bool]:
    key = content_key(text)
    saved = session.get(Extraction, key)
    if saved  is not None and saved.status == "ok" and saved.model == llm.name:
        return key, PostingFacts.model_validate(saved.facts), True
    facts = ask_llm(session, llm, text, posting_id=posting_id)
    row = {"content_hash": key, "facts": facts.model_dump(mode="json") if facts else None, "status": "ok" if facts else "needs_review", "model": llm.name}
    session.exec(insert(Extraction).values(row).on_conflict_do_update(index_elements=["content_hash"], set_=row))
    session.commit()
    return key, facts, False

#Fills in facts for every open posting of a souce that has a description but no facts yet.
def extract_pending(session: Session, source: str, llm = None) -> dict:
    llm = llm or get_llm()
    counts = {"extracted": 0, "cache_hits": 0, "needs_review": 0, "skipped": 0}
    pending = session.exec(
        select(Posting).where(
            Posting.source == source, 
            col(Posting.description).is_not(None), 
            col(Posting.extract_status).is_(None), 
            col(Posting.closed_at).is_(None),
            )
        ).all()
    for posting in pending:
        if SENIOR_TITLE.search(posting.title) or posting.level in ("senior", "mid", "event"):
            posting.extract_status = "skipped"
            counts["skipped"] += 1
        else:
            key, facts, hit = get_facts(session, llm, clean_text(posting.description), posting_id=posting.id)
            posting.content_hash, posting.extract_status = key, "ok" if facts else "needs_review"
            counts["cache_hits" if hit else "extracted" if facts else "needs_review"] += 1
        session.add(posting)
        session.commit()
    log.info("extract %s, %s", source, counts)
    return counts