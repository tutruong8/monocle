"""Sunday report shows where your applications stand in a single pdf"""
from datetime import timedelta
from pathlib import Path
from fpdf import FPDF
from sqlalchemy import func
from sqlmodel import Session, select, col
from app.models import Match, Posting, User, utc_now
from app.reports.digest import claim, is_internship, local_today
from app.reports.mailer import send_email


#might be using this font bc i myself is viet
FONTS = Path(__file__).parent / "fonts"  # Be Vietnam Pro, under the SIL Open Font License (OFL.txt)
FONT = "BeVietnamPro"

#1 day, 2 days, the s only when it isn't exactly 1 day
def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"

def build_weekly_pdf(session: Session, user: User) -> bytes:
    now, today = utc_now(), local_today()
    week_ago = now - timedelta(days=7)
    mine = select(Match, Posting).join(Posting, col(Posting.id) == col(Match.posting_id)).where(Match.user_id == user.id)
    by_status = session.exec(select(Match.status, func.count()).where(Match.user_id == user.id, col(Match.status).is_not(None))
                             .group_by(Match.status).order_by(func.count().desc())).all()
    applied = session.exec(mine.where(Match.status == "applied", col(Match.status_at) >= week_ago).order_by(col(Match.status_at))).all()
    new = session.exec(mine.where(col(Match.passed).is_(True), col(Posting.first_seen_at) >= week_ago)).all()
    saved = session.exec(mine.where(Match.status == "saved").order_by(col(Match.status_at)).limit(10)).all()

    pdf = FPDF()
    pdf.add_font(FONT, "", FONTS / "BeVietnamPro-Regular.ttf")
    pdf.add_font(FONT, "B", FONTS / "BeVietnamPro-Bold.ttf")
    pdf.set_title("Monocle weekly report")
    pdf.add_page()

    def heading(text: str) -> None:
        pdf.set_font(FONT, "B", 13)
        pdf.cell(0, 10, text, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font(FONT, size=10)

    def line(text: str) -> None:
        pdf.multi_cell(0, 6, text, new_x="LMARGIN", new_y="NEXT")

    pdf.set_font(FONT, "B", 16)
    pdf.cell(0, 12, f"Monocle weekly report - {today:%B %d, %Y}", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(FONT, size=10)
    line(f"For {user.email}")

    heading("Your applications by status")
    for status, count in by_status or [("nothing tracked yet", 0)]:
        line(f"{status}: {count}")

    heading("This week")
    interns = sum(1 for _, posting in new if is_internship(posting))
    line(f"{plural(len(new), 'new posting')} passed your rules ({len(new) - interns} full-time, {plural(interns, 'internship')}).")
    line(f"You applied to {len(applied)}:" if applied else "No new applications this week.")
    for match, posting in applied:
        line(f"  {match.status_at:%a %b %d}  {posting.company} - {posting.title}")

    heading('Still "saved" the longest')
    for match, posting in saved:
        line(f"  {plural((now - match.status_at).days, 'day')}  {posting.company} - {posting.title}")
    if not saved:
        line("  Nothing saved and waiting.")
    return bytes(pdf.output())

#PDF as an attachment, at most once per user per sunday
def send_weekly_reports(session: Session) -> dict:
    counts = {"sent": 0, "already_sent": 0}
    today, now = local_today(), utc_now()
    for user in session.exec(select(User)).all():
        report = claim(session, user.id, "weekly", today)
        if report is None:
            counts["already_sent"] += 1
            continue
        send_email(user.email, f"Monocle weekly report - {today:%b %d}", "Your weekly report is attached.",
                   pdf=(f"monocle-weekly-{today}.pdf", build_weekly_pdf(session, user)))
        report.sent_at = now
        session.add(report)
        session.commit()
        counts["sent"] += 1
    return counts