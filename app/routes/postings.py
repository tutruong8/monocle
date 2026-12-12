from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from sqlmodel import col, select

from app.auth import CurrentUser
from app.db import SessionDep
from app.models import Match, Posting, utc_now
from app.schemas import AppStatus, PostingOut, StatusIn

router = APIRouter(tags=["postings"])


def _out(posting: Posting, match: Match | None) -> PostingOut:
    # model_validate reads the posting's attributes, reloading them if a commit expired them; model_dump() would not.
    return PostingOut.model_validate(posting, update={"passed": match.passed if match else None,
                                                      "reasons": match.reasons if match else [],
                                                      "status": match.status if match else None})


@router.get("/postings", response_model=list[PostingOut])
def list_postings(
    user: CurrentUser,
    session: SessionDep,
    passed: bool | None = None,
    status: AppStatus | None = None,
    since: datetime | None = None,
    level: Literal["new_grad", "intern"] | None = None,
    include_closed: bool = False,
    limit: int = Query(default=50, ge=1, le=500),
):
    # Postings with your verdict on each: ?passed=true for the ones worth reading
    query = select(Posting, Match).join(
        Match, (col(Match.posting_id) == col(Posting.id)) & (col(Match.user_id) == user.id), isouter=True
    )
    if passed is not None:
        query = query.where(Match.passed == passed)
    if status is not None:
        query = query.where(Match.status == status.value)
    if since is not None:
        query = query.where(col(Posting.first_seen_at) >= since)
    if level is not None:
        query = query.where(Posting.level == level)
    if not include_closed:
        query = query.where(col(Posting.closed_at).is_(None))
    rows = session.exec(query.order_by(col(Posting.first_seen_at).desc(), col(Posting.id).desc()).limit(limit)).all()
    return [_out(posting, match) for posting, match in rows]

# Track where you are with a posting: saved, applied, interviewing, offer, rejected, not_interested, or null.
@router.patch("/postings/{posting_id}/status", response_model=PostingOut)
def set_status(posting_id: int, data: StatusIn, user: CurrentUser, session: SessionDep):
    posting = session.get(Posting, posting_id)
    if posting is None:
        raise HTTPException(status_code=404, detail="No such posting")
    match = session.exec(select(Match).where(Match.user_id == user.id, Match.posting_id == posting_id)).first()
    if match is None:  # tracking a posting the rules haven't seen yet
        match = Match(user_id=user.id, posting_id=posting_id)
    match.status = data.status.value if data.status else None
    match.status_at = utc_now()
    session.add(match)
    session.commit()
    session.refresh(match)
    return _out(posting, match)