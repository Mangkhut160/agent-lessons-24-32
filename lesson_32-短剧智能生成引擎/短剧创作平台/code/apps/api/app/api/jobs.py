from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.projects import get_active_project
from app.api.serializers import job_data
from app.jobs.service import cancel_job, get_job, retry_job
from app.models.entities import Job
from app.models.enums import JobState
from app.schemas.common import ApiResponse
from app.schemas.job import JobOut

router = APIRouter(tags=["jobs"])


@router.get(
    "/projects/{project_id}/jobs",
    response_model=ApiResponse[list[JobOut]],
)
def list_project_jobs(
    project_id: str,
    state: JobState | None = Query(default=None),
    status: JobState | None = Query(default=None),
    job_type: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    get_active_project(db, project_id)
    selected_state = state or status
    statement = select(Job).where(Job.project_id == project_id)
    if selected_state is not None:
        statement = statement.where(Job.state == selected_state)
    if job_type:
        statement = statement.where(Job.job_type == job_type)
    jobs = db.scalars(
        statement.order_by(Job.created_at.desc(), Job.id.desc())
    ).all()
    return {"data": [job_data(job) for job in jobs], "message": "ok"}


@router.get("/jobs/{job_id}", response_model=ApiResponse[JobOut])
def get_job_detail(job_id: str, db: Session = Depends(get_db)) -> dict:
    return {"data": job_data(get_job(db, job_id)), "message": "ok"}


@router.delete("/jobs/{job_id}", response_model=ApiResponse[JobOut])
def cancel_job_endpoint(job_id: str, db: Session = Depends(get_db)) -> dict:
    job = cancel_job(db, job_id)
    if job.state == JobState.RUNNING:
        message = "已提交取消请求"
    elif job.state == JobState.CANCELED:
        message = "任务已取消"
    else:
        message = "任务状态未变化"
    return {"data": job_data(job), "message": message}


@router.post("/jobs/{job_id}/retry", response_model=ApiResponse[JobOut])
def retry_job_endpoint(job_id: str, db: Session = Depends(get_db)) -> dict:
    job = retry_job(db, job_id)
    return {"data": job_data(job), "message": "重试任务已入队"}
