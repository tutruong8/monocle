"""Keeps verdicts current: Rules land here and results land in matches."""
from datetime import date

from pydantic import ValidationError
from sqlalchemy import or_
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, select

from app.llm import PostingFacts
from app.models import Extraction, Match, Posting, Profile, utc_now
from app.rules import evaluate

BATCH = 1000

def load_facts(extraction: Extraction | None) -> PostingFacts | None:
    if extraction is None or extraction.facts is None:
        return None
    try:
        return PostingFacts.model_validate(extraction.facts)
    except ValidationError:
        return None

# Run rules on every open post (or source) for every profile and save the verdicts. Postings still waiting for the model are left for later. Application status isn't considered
def refresh_matches(session: Session, user_id: int | None = None, source: str | None = None) -> int:
    profiles = session.exec(
        select(Profile).where(Profile.user_id == user_id)).all()
    query = (
        select(Posting, Extraction)
        .join(Extraction, col(Extraction.content_hash) == col(Posting.content_hash), isouter=True)
        .where(col(Posting.closed_at).is_(None))
        .where(or_(col(Posting.description).is_(None), col(Posting.extract_status).is_not(None)))
    )
    if source is not None:
        query = query.where(Posting.source == source)
    rows = [(posting, load_facts(extraction)) for posting, extraction in session.exec(query).all()]
    today, now = date.today(), utc_now()
    values = []
    for profile in profiles:
        for posting, facts in rows:
            verdict = evaluate(posting, facts, profile, today)
            values.append({
                "user_id": profile.user_id,
                "posting_id": posting.id,
                "passed": verdict.passed,
                "reasons": verdict.reasons,
                "evaluated_at": now,
            })
        for i in range(0, len(values), BATCH):
            stmt = insert(Match).values(values[i:i+BATCH])
            smt = stmt.on_conflict_do_update(
                index_elements=["user_id", "posting_id"],
                set_={
                    "passed": stmt.excluded.passed,
                    "reasons": stmt.excluded.reasons,
                    "evaluated_at": stmt.excluded.evaluated_at,
                },
            )
            session.exec(smt)
        session.commit()
    return len(values)
