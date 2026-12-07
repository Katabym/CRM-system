"""Сотрудники: список, метрики, карточка, резерв, подтверждение регистраций,
создание админом, назначение ролей."""
from __future__ import annotations

import random
import string
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import hash_password
from ..database import get_db
from ..deps import get_current_user, require_admin, require_management
from ..models import Task, TaskAssignee, TaskStatus, User, UserStatus
from ..schemas import (
    RoleUpdate,
    TaskListItem,
    UserCreateByAdmin,
    UserOut,
    UserShort,
    UserUpdate,
    UserWithStats,
)
from ..timeutil import today_msk

router = APIRouter(prefix="/api/users", tags=["users"])


def _month_start() -> datetime:
    today = today_msk()
    return datetime(today.year, today.month, 1)


def _user_stats(db: Session, user_id: int) -> tuple[int, int]:
    """Всего задач (ответственный или создатель) и закрыто за текущий месяц."""
    assigned_ids = select(TaskAssignee.task_id).where(TaskAssignee.user_id == user_id)
    total = db.scalar(
        select(func.count(func.distinct(Task.id))).where(
            (Task.creator_id == user_id) | (Task.id.in_(assigned_ids))
        )
    ) or 0
    closed = db.scalar(
        select(func.count(func.distinct(Task.id))).where(
            ((Task.creator_id == user_id) | (Task.id.in_(assigned_ids)))
            & (Task.status == TaskStatus.done)
            & (Task.completed_at >= _month_start())
        )
    ) or 0
    return total, closed


# ---------- Список сотрудников для выпадающих списков (все активные) ----------
@router.get("/active", response_model=list[UserShort])
def active_users(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    users = db.scalars(
        select(User).where(User.status == UserStatus.active).order_by(User.full_name)
    ).all()
    return users


# ---------- Панель "Сотрудники" (начальник/админ) ----------
@router.get("", response_model=list[UserWithStats])
def list_employees(
    reserve: bool = Query(False, description="показать сотрудников из резерва"),
    db: Session = Depends(get_db),
    user: User = Depends(require_management),
):
    target_status = UserStatus.reserve if reserve else UserStatus.active
    users = db.scalars(
        select(User).where(User.status == target_status).order_by(User.full_name)
    ).all()
    result = []
    for u in users:
        total, closed = _user_stats(db, u.id)
        data = UserWithStats.model_validate(u).model_copy(
            update={"total_tasks": total, "closed_this_month": closed}
        )
        result.append(data)
    return result


# ---------- Ожидающие подтверждения ----------
@router.get("/pending", response_model=list[UserOut])
def pending_users(
    db: Session = Depends(get_db),
    user: User = Depends(require_management),
):
    users = db.scalars(
        select(User).where(User.status == UserStatus.pending).order_by(User.created_at)
    ).all()
    return users


@router.post("/{user_id}/approve", response_model=UserOut)
def approve_user(
    user_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_management),
):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    if target.status != UserStatus.pending:
        raise HTTPException(status_code=400, detail="Пользователь не в статусе ожидания")
    target.status = UserStatus.active
    db.commit()
    db.refresh(target)
    return target


@router.post("/{user_id}/reject", status_code=204)
def reject_user(
    user_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_management),
):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    if target.status != UserStatus.pending:
        raise HTTPException(status_code=400, detail="Отклонить можно только ожидающую регистрацию")
    db.delete(target)
    db.commit()


# ---------- Резерв (вкл/выкл доступа) ----------
@router.post("/{user_id}/toggle-reserve", response_model=UserOut)
def toggle_reserve(
    user_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_management),
):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    if target.status == UserStatus.pending:
        raise HTTPException(status_code=400, detail="Сначала подтвердите регистрацию")
    target.status = (
        UserStatus.reserve if target.status == UserStatus.active else UserStatus.active
    )
    db.commit()
    db.refresh(target)
    return target


# ---------- Карточка сотрудника с его задачами ----------
@router.get("/{user_id}/tasks", response_model=list[TaskListItem])
def employee_tasks(
    user_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_management),
):
    assigned_ids = select(TaskAssignee.task_id).where(TaskAssignee.user_id == user_id)
    tasks = db.scalars(
        select(Task)
        .where((Task.creator_id == user_id) | (Task.id.in_(assigned_ids)))
        .order_by(Task.created_at.desc())
    ).unique().all()
    return tasks


@router.get("/{user_id}", response_model=UserWithStats)
def get_employee(
    user_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_management),
):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    total, closed = _user_stats(db, target.id)
    return UserWithStats.model_validate(target).model_copy(
        update={"total_tasks": total, "closed_this_month": closed}
    )


# ---------- Создание сотрудника админом (сразу активен) ----------
@router.post("", response_model=UserOut, status_code=201)
def create_user_admin(
    data: UserCreateByAdmin,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    exists = db.scalar(select(User).where(User.email == data.email))
    if exists:
        raise HTTPException(status_code=409, detail="Email уже используется")
    new_user = User(
        full_name=data.full_name,
        position=data.position,
        birth_date=data.birth_date,
        email=data.email,
        password_hash=hash_password(data.password),
        phone=(data.phone or "").strip() or None,
        role=data.role,
        status=UserStatus.active,  # админ подтверждает автоматически
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user


# ---------- Редактирование профиля сотрудника (руководство) ----------
@router.patch("/{user_id}", response_model=UserOut)
def update_employee(
    user_id: int,
    data: UserUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_management),
):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    fields = data.model_dump(exclude_unset=True)
    if "email" in fields and fields["email"] and fields["email"] != target.email:
        exists = db.scalar(select(User).where(User.email == fields["email"]))
        if exists:
            raise HTTPException(status_code=409, detail="Email уже используется")
    if "phone" in fields:
        fields["phone"] = (fields["phone"] or "").strip() or None

    for key, value in fields.items():
        setattr(target, key, value)
    db.commit()
    db.refresh(target)
    return target


# ---------- Назначение ролей (админ) ----------
@router.patch("/{user_id}/role", response_model=UserOut)
def set_role(
    user_id: int,
    data: RoleUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    target.role = data.role
    db.commit()
    db.refresh(target)
    return target
