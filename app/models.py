from datetime import date, datetime, timezone
from sqlalchemy import JSON, Column, DateTime, UniqueConstraint
from sqlmodel import Field, SQLModel

def utc_now() -> datetime:
    return datetime.now(timezone.utc)

class Posting(SQLModel, table=True):
    __tablename__ = "postings"

    id: int | None = Field(default=None, primary_key=True)
    source: str
    external_id: str
    url_norm: str = Field(unique=True)
    company: str
    title: str
    level: str = "unknown"
    terms: str | None = None
    locations: str | None = None
    description: str | None = None
    first_seen_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True))
    last_seen_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True))
    closed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    content_hash: str | None = None #Which extraction holds posting's facts
    extract_status: str | None = None #None, ok, needs_review, skipped
    role: str | None = None #Source's own category, in your words (community lists)
    degrees: list[str] | None = Field(default=None, sa_column=Column(JSON)) #Sources own degree list

class Run(SQLModel, table=True):
    __tablename__ = "runs"
    id: int | None = Field(default=None, primary_key=True)
    source: str
    started_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True))
    finished_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    ok: bool = False
    counts: dict = Field(default_factory=dict, sa_column=Column(JSON))
    error: str | None = None
    etag: str | None = None #Ver of source this run saved (community list only))

class User(SQLModel, table = True):
    __tablename__ = "users"
    id: int | None = Field(default=None, primary_key=True)
    email: str = Field(unique=True, index=True)
    pass_hash: str
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True))

class Profile(SQLModel, table = True):
    __tablename__ = "profiles"
    user_id: int = Field(foreign_key="users.id", primary_key=True)
    levels: list[str] = Field(default_factory=lambda: ["new_grad"], sa_column=Column(JSON))
    degree: str = "bachelors"
    grad_date: date | None = None
    ms_start: date | None = None
    max_years: int = 1
    locations: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    remote_ok: bool = True
    stack: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    roles: list[str] = Field(default_factory=list, sa_column=Column(JSON)) #empty = any role

class WatchlistItem(SQLModel, table=True):
    __tablename__ = "watchlist"
    __table_args__ = (UniqueConstraint("user_id", "ats", "board"),)
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    ats: str
    board: str
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True))

class Job(SQLModel, table=True):
    __tablename__="jobs"
    id: int | None = Field(default=None, primary_key=True)
    kind: str
    payload: dict = Field(default_factory=dict, sa_column=Column(JSON))
    source: str = Field(index=True)
    status: str = Field(default="queued", index=True)
    attempts: int = 0
    run_after: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True))
    run_id: int | None = None
    error: str | None = None
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True))
    started_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    finished_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))

class Extraction(SQLModel, table=True):
    __tablename__ = "extractions"
    content_hash: str = Field(primary_key=True) #sha256 of extractor version + cleaned text
    facts: dict | None = Field(default=None, sa_column=Column(JSON)) #None when the model never gave valid output
    status: str #ok or needs_review
    model: str
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True))

class LlmCall(SQLModel, table=True):
    __tablename__ = "llm_calls"
    id: int | None = Field(default=None, primary_key=True)
    posting_id: int | None = Field(default=None, index=True) #None for POST /extract
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    cost_usd: float = 0.0
    ok: bool = False
    error: str | None = None
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True))

#One user's verdict on one posting, plus where they are w it
class Match (SQLModel, table=True):
    __tablename__ = "matches"
    __table_args__ = (UniqueConstraint("user_id", "posting_id"),)
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    posting_id: int = Field(foreign_key="postings.id", index=True)
    passed: bool = False
    reasons: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    status: str | None = None
    status_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    notified_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    evaluated_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))

#One row per user, kind and day: proof email went out so it nevert goes out twice
class Digest(SQLModel, table=True):
    __tablename__ = "digests"
    __table_args__ = (UniqueConstraint("user_id", "kind","day"),)
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    kind: str #daily or weekly
    day: date
    sent_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    count: int = 0