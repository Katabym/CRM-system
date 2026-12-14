"""Задания агента: список, создание, изменение, удаление, запуск и история."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, is_management
from ..models import AgentJob, AgentRun, User
from ..schemas import AgentJobIn, AgentJobOut, AgentJobUpdate, AgentRunOut
from ..services import agent_jobs
from ..timeutil import today_msk

router = APIRouter(prefix="/api/agent-jobs", tags=["agent-jobs"])

SCHEDULE_KEYS = (
    "schedule", "day_of_month", "day_of_week", "interval_days", "run_date",
)


def _job_or_404(db: Session, job_id: int) -> AgentJob:
    job = db.get(AgentJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Задание не найдено")
    return job


def _check_access(job: AgentJob, user: User) -> None:
    if not is_management(user) and job.created_by != user.id:
        raise HTTPException(status_code=403, detail="Недостаточно прав")


def _validate(job: AgentJob) -> None:
    """Проверить поля расписания и заполнить значения по умолчанию."""
    schedule = (job.schedule or "monthly").strip()
    if schedule not in agent_jobs.SCHEDULES:
        raise HTTPException(status_code=400, detail="Неизвестная периодичность")
    job.schedule = schedule

    if schedule == "monthly":
        job.day_of_month = int(job.day_of_month or 1)
        if not 1 <= job.day_of_month <= 28:
            raise HTTPException(status_code=400, detail="Число месяца — от 1 до 28")
        job.day_of_week = None
        job.interval_days = None
        job.run_date = None
    elif schedule == "weekly":
        job.day_of_week = int(job.day_of_week or 1)
        if not 1 <= job.day_of_week <= 7:
            raise HTTPException(status_code=400, detail="День недели — от 1 (Пн) до 7 (Вс)")
        job.day_of_month = None
        job.interval_days = None
        job.run_date = None
    elif schedule == "interval":
        job.interval_days = int(job.interval_days or 0)
        if job.interval_days < 1:
            raise HTTPException(status_code=400, detail="Укажите, через сколько дней повторять")
        job.day_of_month = None
        job.day_of_week = None
        job.run_date = None
    elif schedule == "once":
        if not job.run_date:
            raise HTTPException(status_code=400, detail="Укажите дату разового запуска")
        if job.run_date < today_msk():
            raise HTTPException(status_code=400, detail="Дата разового запуска уже прошла")
        job.day_of_month = None
        job.day_of_week = None
        job.interval_days = None


@router.get("", response_model=list[AgentJobOut])
def list_jobs(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    stmt = select(AgentJob).order_by(AgentJob.is_active.desc(), AgentJob.id.desc())
    if not is_management(user):
        stmt = stmt.where(AgentJob.created_by == user.id)
    jobs = db.scalars(stmt).all()
    return [agent_jobs.job_to_dict(db, job) for job in jobs]


@router.post("", response_model=AgentJobOut, status_code=201)
def create_job(
    data: AgentJobIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    job = AgentJob(
        title=data.title.strip(),
        prompt=data.prompt or "",
        model=(data.model or "").strip(),
        use_web=bool(data.use_web),
        save_to_storage=bool(data.save_to_storage),
        schedule=data.schedule or "monthly",
        day_of_month=data.day_of_month,
        day_of_week=data.day_of_week,
        interval_days=data.interval_days,
        run_date=data.run_date,
        recipient_user_ids=json.dumps([int(x) for x in (data.recipient_user_ids or [])]),
        recipient_emails=data.recipient_emails or "",
        project_id=data.project_id,
        contractor_id=data.contractor_id,
        created_by=user.id,
        is_active=bool(data.is_active),
    )
    _validate(job)
    job.next_run_date = agent_jobs.current_next_date(job)
    db.add(job)
    db.commit()
    db.refresh(job)
    return agent_jobs.job_to_dict(db, job)


@router.get("/{job_id}", response_model=AgentJobOut)
def get_job(job_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    job = _job_or_404(db, job_id)
    _check_access(job, user)
    return agent_jobs.job_to_dict(db, job)


@router.patch("/{job_id}", response_model=AgentJobOut)
def update_job(
    job_id: int,
    data: AgentJobUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    job = _job_or_404(db, job_id)
    _check_access(job, user)
    fields = data.model_dump(exclude_unset=True)
    if "recipient_user_ids" in fields:
        ids = fields.pop("recipient_user_ids") or []
        fields["recipient_user_ids"] = json.dumps([int(x) for x in ids])
    if "title" in fields and fields["title"] is not None:
        fields["title"] = fields["title"].strip()
    if "model" in fields and fields["model"] is not None:
        fields["model"] = fields["model"].strip()
    schedule_touched = any(k in fields for k in SCHEDULE_KEYS)

    for key, value in fields.items():
        setattr(job, key, value)
    _validate(job)

    if schedule_touched or job.next_run_date is None:
        if fields.get("is_active") is False and not schedule_touched:
            pass
        else:
            job.next_run_date = agent_jobs.current_next_date(job)
    if job.is_active and job.next_run_date is None and job.schedule != "once":
        job.next_run_date = agent_jobs.current_next_date(job)

    db.commit()
    db.refresh(job)
    return agent_jobs.job_to_dict(db, job)


@router.delete("/{job_id}", status_code=204)
def delete_job(job_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    job = _job_or_404(db, job_id)
    _check_access(job, user)
    db.execute(delete(AgentRun).where(AgentRun.job_id == job_id))
    db.delete(job)
    db.commit()


@router.post("/{job_id}/run")
def run_job_now(job_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    job = _job_or_404(db, job_id)
    _check_access(job, user)
    result = agent_jobs.run_job(db, job, actor_id=user.id)
    job = db.get(AgentJob, job_id)
    return {"result": result, "job": agent_jobs.job_to_dict(db, job)}


@router.get("/{job_id}/runs", response_model=list[AgentRunOut])
def job_runs(
    job_id: int,
    limit: int = 30,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    job = _job_or_404(db, job_id)
    _check_access(job, user)
    runs = db.scalars(
        select(AgentRun)
        .where(AgentRun.job_id == job_id)
        .order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
        .limit(max(1, min(limit, 100)))
    ).all()
    return [agent_jobs.run_to_dict(run) for run in runs]
