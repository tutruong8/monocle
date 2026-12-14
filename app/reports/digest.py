"8:00 digest: new postings that passed your rules since your last one, sent at most 1x per day"
import html
import os
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, select

from app.models import Digest, Match, Posting, User, utc_now
from app.reports.mailer import send_email

MAX_PER_SECTION = 25

#Today in user's timezone (TZ in .env) so digest's day matches your calendar, not UTC
def local_today() -> date:
    return datetime.now(ZoneInfo(os.environ.get("TZ", "UTC"))).date()

#Write today's row first. Return only if nothing has gone out yet so running twice in a day doesn't send twice. If row already exists, return None.
def claim(session: Session, user_id: int, kind: str, day: date) -> Digest | None:
    session.exec(insert(Digest).values(user_id=user_id, kind=kind, day=day).on_conflict_do_nothing())
    session.commit()
    digest = session.exec(select(Digest).where(Digest.user_id==user_id, Digest.kind==kind, Digest.day==day)).one()
    return None if digest.sent_at else digest

def last_sent(session: Session, user_id: int, kind: str) -> datetime | None:
    query = (select(Digest.sent_at)
             .where(Digest.user_id==user_id, Digest.kind==kind, col(Digest.sent_at).is_not(None))
             .order_by(col(Digest.sent_at).desc()).limit(1))
    return session.exec(query).one_or_none()

#Open postings first seen since since 'since' that passed for this user and hasn't been in a digest yet
def new_passes(session: Session, user_id: int, since: datetime) -> list[tuple[Posting, Match]]:
    query = (
        select(Posting, Match)
        .join(Match, col(Match.posting_id) == col(Posting.id))
        .where(Match.user_id == user_id, col(Match.passed).is_(True), col(Match.notified_at).is_(None))
        .where(col(Posting.closed_at).is_(None), col(Posting.first_seen_at) >= since)
        .order_by(col(Posting.first_seen_at).desc())
    )
    return session.exec(query).all()

def is_internship(posting: Posting) -> bool:
    return posting.level == "intern" or bool(re.search(r"\bintern", posting.title, re.IGNORECASE))

#Subject, plain text and HTML, with full-time section and internship secction if any.
def render(rows: list[tuple[Posting, Match]]) -> tuple[str, str, str]:
    sections = [("Full-time", [r for r in rows if not is_internship(r[0])]), ("Internships", [r for r in rows if is_internship(r[0])])]
    n = len(rows)
    subject = f"Monocle: {n} new posting{'s' if n != 1 else ''} worth your time"
    text, page = [], [f"<h1 style='font-size:18px'>{html.escape(subject)}</h1>"]
    for title, items in sections:
        if not items:
            continue
        text.append(f"{title} ({len(items)})")
        page.append(f"<h2 style='font-size:16px'>{title} ({len(items)})</h2><ul>")
        for posting, match in items[:MAX_PER_SECTION]:
            tag = " (unverified)" if match.reasons else ""  # a pass only has reasons when it couldn't be fully checked
            where = f" | {posting.locations}" if posting.locations else ""
            text.append(f"- {posting.company} | {posting.title}{where}{tag}\n  {posting.url_norm}")
            page.append(f"<li><a href='{html.escape(posting.url_norm)}'>{html.escape(posting.title)}</a> | "
                        f"{html.escape(posting.company)}{html.escape(where)}<small style='color:#666'>{tag}</small></li>")
        if len(items) > MAX_PER_SECTION:
            more = f"...and {len(items) - MAX_PER_SECTION} more: GET /postings?passed=true"
            text.append(more)
            page.append(f"<li>{html.escape(more)}</li>")
        text.append("")
        page.append("</ul>")
    footer = "(unverified): no description to read, so years and graduation dates weren't checked. Change what passes with PUT /me/profile."
    return subject, "\n".join(text + [footer]), "\n".join(page + [f"<p><small>{footer}</small></p>"])

#One email per user with new passes. Safe to run as often as you like: each user gets at most one a day
def send_daily_digests(session: Session) -> dict:
    counts = {"sent": 0, "already_sent": 0, "nothing_new": 0}
    today, now = local_today(), utc_now()
    for user in session.exec(select(User)).all():
        digest = claim(session, user.id, "daily", today)
        if digest is None:
            counts["already_sent"] += 1
            continue
        rows = new_passes(session, user.id, since=last_sent(session, user.id, "daily") or now - timedelta(days=1))
        if rows:
            subject, text, page = render(rows)
            send_email(user.email, subject, text, page) #if fail, sent_at stays emptty and the retry sends it
            ids = [posting.id for posting, _ in rows]
            session.exec(
                update(Match)
                .where(col(Match.user_id) == user.id, col(Match.posting_id).in_(ids))
                .values(notified_at=now)
                )
        digest.sent_at, digest.count = now, len(rows)
        session.add(digest)
        session.commit()
        counts["sent" if rows else "nothing_new"] += 1
    return counts