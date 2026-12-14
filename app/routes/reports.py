from fastapi import APIRouter, Depends, Response

from app.auth import CurrentUser, current_user
from app.db import SessionDep
from app.reports.digest import send_daily_digests
from app.reports.weekly_pdf import build_weekly_pdf, send_weekly_reports

router = APIRouter(tags=["reports"])

#This week's report for you as a PDF
@router.get("/reports/weekly.pdf")
def weekly_pdf(user: CurrentUser, session: SessionDep):
    return Response(build_weekly_pdf(session, user), media_type="application/pdf",
                    headers={"Content-Disposition": 'inline; filename="monocle-weekly.pdf"'})

#Run 8:00 digest right now for every user. Safe to call twice: nobody gets two in a day.
@router.post("/admin/reports/daily", dependencies=[Depends(current_user)])
def send_daily_now(session: SessionDep):
    return send_daily_digests(session)

#Run Sunday report right now, for every user. Once per day
@router.post("/admin/reports/weekly", dependencies=[Depends(current_user)])
def send_weekly_now(session: SessionDep):
    return send_weekly_reports(session)