from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import col, select

from app.auth import current_user
from app.db import SessionDep
from app.jobs import enqueue_scheduled_ingests
from app.models import Job

router = APIRouter(tags=["jobs"], dependencies=[Depends(current_user)])

@router.get("/jobs/{job_id}", response_model=Job)
def get_job(job_id: int, session: SessionDep):
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job

@router.get("/admin/jobs", response_model=list[Job])
def list_jobs(session: SessionDep, limit: int = 20):
    return session.exec(select(Job).order_by(col(Job.id).desc()).limit(limit)).all()


@router.post("/admin/schedule/ingest", status_code=202)
def run_schedule_now():
    return {"job_ids": enqueue_scheduled_ingests()}