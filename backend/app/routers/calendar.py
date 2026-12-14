"""Календарь: задачи, попадающие в видимый диапазон дат."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, is_management
from ..models import CLOSED_TASK_STATUSES, Task, TaskStatus, User
from ..schemas import TaskListItem

router = APIRouter(prefix="/api/calendar", tags=["calendar"])


@router.get("", response_model=list[TaskListItem])
def calendar_tasks(
    date_from: date = Query(..., alias="from"),
    date_to: date = Query(..., alias="to"),
    user_id: list[int] | None = Query(None, description="фильтр по сотрудникам (руководство)"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Задачи, у которых отрезок [дата постановки, дедлайн] пересекает диапазон."""
    start = func.date(Task.created_at)
    end = func.coalesce(Task.deadline, start)

    stmt = select(Task).where(
        and_(start <= date_to, end >= date_from, Task.status != TaskStatus.cancelled)
    )

    if not is_management(user):
        # работник, юрист, бухгалтер — только свои задачи
        stmt = stmt.where(
            or_(Task.creator_id == user.id, Task.assignees.any(User.id == user.id))
        )
    elif user_id:
        stmt = stmt.where(Task.assignees.any(User.id.in_(user_id)))

    stmt = stmt.order_by(Task.created_at.asc())
    return db.scalars(stmt).unique().all()


@router.get("/deadlines", response_model=list[TaskListItem])
def calendar_deadlines(
    date_from: date = Query(..., alias="from"),
    date_to: date = Query(..., alias="to"),
    user_id: list[int] | None = Query(None, description="фильтр по сотрудникам (руководство)"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Незавершённые задачи с дедлайном в диапазоне дат.

    Календарь показывает по этим задачам количество дедлайнов каждого
    сотрудника в день. Завершённые и снятые задачи не учитываются.
    """
    stmt = select(Task).where(
        Task.deadline.is_not(None),
        Task.deadline >= date_from,
        Task.deadline <= date_to,
        Task.status.notin_(list(CLOSED_TASK_STATUSES)),
    )
    if not is_management(user):
        # работник, юрист, бухгалтер — только свои задачи
        stmt = stmt.where(
            or_(Task.creator_id == user.id, Task.assignees.any(User.id == user.id))
        )
    elif user_id:
        stmt = stmt.where(Task.assignees.any(User.id.in_(user_id)))

    stmt = stmt.order_by(Task.deadline.asc(), Task.id.asc())
    return db.scalars(stmt).unique().all()
