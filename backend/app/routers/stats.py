"""Статистика: сводка по выполнению задач и дедлайнам."""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, is_management
from ..models import CLOSED_TASK_STATUSES, Project, Task, TaskAssignee, TaskStatus, User
from ..schemas import StatsOut
from ..timeutil import today_msk

router = APIRouter(prefix="/api/stats", tags=["stats"])


def _scope_filter(stmt, user: User):
    """Работник видит только свои задачи; руководство — все."""
    if is_management(user):
        return stmt
    assigned_ids = select(TaskAssignee.task_id).where(TaskAssignee.user_id == user.id)
    return stmt.where((Task.creator_id == user.id) | (Task.id.in_(assigned_ids)))


@router.get("", response_model=StatsOut)
def stats(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    today = today_msk()
    month_start = datetime(today.year, today.month, 1)

    base = _scope_filter(select(func.count(func.distinct(Task.id))), user).where(
        Task.status != TaskStatus.cancelled
    )
    total = db.scalar(base) or 0

    def count_by_status(status: TaskStatus) -> int:
        s = _scope_filter(select(func.count(func.distinct(Task.id))), user).where(Task.status == status)
        return db.scalar(s) or 0

    assigned = count_by_status(TaskStatus.assigned)
    in_progress = count_by_status(TaskStatus.in_progress)
    done = count_by_status(TaskStatus.done)

    done_month_stmt = _scope_filter(select(func.count(func.distinct(Task.id))), user).where(
        Task.status == TaskStatus.done, Task.completed_at >= month_start
    )
    done_this_month = db.scalar(done_month_stmt) or 0

    overdue_stmt = _scope_filter(select(func.count(func.distinct(Task.id))), user).where(
        Task.status.notin_(list(CLOSED_TASK_STATUSES)), Task.deadline < today
    )
    overdue = db.scalar(overdue_stmt) or 0

    soon_stmt = _scope_filter(select(func.count(func.distinct(Task.id))), user).where(
        Task.status.notin_(list(CLOSED_TASK_STATUSES)),
        Task.deadline >= today,
        Task.deadline <= today + timedelta(days=2),
    )
    due_soon = db.scalar(soon_stmt) or 0

    # по проектам
    by_project = []
    projects = db.scalars(select(Project)).all()
    for p in projects:
        p_total = db.scalar(
            _scope_filter(select(func.count(func.distinct(Task.id))), user).where(
                Task.project_id == p.id, Task.status != TaskStatus.cancelled
            )
        ) or 0
        p_done = db.scalar(
            _scope_filter(select(func.count(func.distinct(Task.id))), user).where(
                Task.project_id == p.id, Task.status == TaskStatus.done
            )
        ) or 0
        by_project.append({"project": p.name, "total": p_total, "done": p_done})

    return StatsOut(
        total=total,
        assigned=assigned,
        in_progress=in_progress,
        done=done,
        done_this_month=done_this_month,
        overdue=overdue,
        due_soon=due_soon,
        by_project=by_project,
    )
