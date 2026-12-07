"""Задачи: список с фильтрами, детали, создание, обновление, удаление,
комментарии и вложения."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
)
from fastapi.responses import FileResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import get_current_user
from ..models import (
    Attachment,
    Comment,
    Project,
    Task,
    TaskStatus,
    TaskTag,
    User,
)
from ..schemas import (
    CommentCreate,
    CommentOut,
    TaskCreate,
    TaskDetail,
    TaskListItem,
    TaskUpdate,
)
from ..services.notifier import notify_user
from ..services.task_utils import can_comment, can_delete, can_edit, task_detail_dict
from ..timeutil import now_msk

router = APIRouter(prefix="/api/tasks", tags=["tasks"])

MAX_FILE_SIZE = 20 * 1024 * 1024  # 20 МБ


def _resolve_assignees(db: Session, ids: list[int]) -> list[User]:
    if not ids:
        return []
    users = db.scalars(select(User).where(User.id.in_(ids))).all()
    return list(users)


def _apply_text_filters(stmt, title: str | None, assignee: str | None, creator: str | None):
    if title:
        stmt = stmt.where(Task.title.ilike(f"%{title}%"))
    if creator:
        stmt = stmt.where(Task.creator.has(User.full_name.ilike(f"%{creator}%")))
    if assignee:
        stmt = stmt.where(Task.assignees.any(User.full_name.ilike(f"%{assignee}%")))
    return stmt


@router.get("", response_model=list[TaskListItem])
def list_tasks(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    project_id: int | None = Query(None),
    scope: str = Query("project", description="project | mine | completed"),
    show_completed: bool = Query(False),
    title: str | None = Query(None),
    assignee: str | None = Query(None),
    creator: str | None = Query(None),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
):
    stmt = select(Task)

    if project_id is not None:
        stmt = stmt.where(Task.project_id == project_id)

    if scope == "mine":
        # задачи где пользователь ответственный ИЛИ создатель, не завершённые по умолчанию
        stmt = stmt.where(
            or_(Task.creator_id == user.id, Task.assignees.any(User.id == user.id))
        )
    elif scope == "completed":
        stmt = stmt.where(
            or_(Task.creator_id == user.id, Task.assignees.any(User.id == user.id))
        ).where(Task.status == TaskStatus.done)

    # Скрытие завершённых (кроме вкладки "Завершённые")
    if scope != "completed" and not show_completed:
        stmt = stmt.where(Task.status != TaskStatus.done)

    if date_from:
        stmt = stmt.where(Task.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        stmt = stmt.where(Task.created_at <= datetime.combine(date_to, datetime.max.time()))

    stmt = _apply_text_filters(stmt, title, assignee, creator)
    stmt = stmt.order_by(Task.created_at.desc())

    tasks = db.scalars(stmt).unique().all()
    return tasks


@router.get("/{task_id}", response_model=TaskDetail)
def get_task(task_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    return task_detail_dict(task)


def _notify_assignees_new(db: Session, task: Task):
    text = (
        f"Вам назначена задача: «{task.title}».\n"
        f"Проект: {task.project.name}. "
        f"Дедлайн: {task.deadline.isoformat() if task.deadline else 'не указан'}."
    )
    for a in task.assignees:
        if a.id == task.creator_id:
            continue
        from ..models import NotificationType
        notify_user(db, a, NotificationType.task_assigned, text, task.id,
                    email_subject="CRM: новая задача")


@router.post("", response_model=TaskDetail, status_code=201)
def create_task(
    data: TaskCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    project = db.get(Project, data.project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Проект не найден")

    task = Task(
        project_id=data.project_id,
        creator_id=user.id,
        title=data.title,
        description=data.description,
        stages=data.stages,
        tag=data.tag,
        status=data.status,
        deadline=data.deadline,
        initiator_comment=data.initiator_comment,
    )
    task.assignees = _resolve_assignees(db, data.assignee_ids)
    db.add(task)
    db.commit()
    db.refresh(task)
    _notify_assignees_new(db, task)
    db.refresh(task)
    return task_detail_dict(task)


@router.patch("/{task_id}", response_model=TaskDetail)
def update_task(
    task_id: int,
    data: TaskUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")

    # Редактировать может создатель, любой ответственный или начальник/админ
    if not can_edit(task, user):
        raise HTTPException(status_code=403, detail="Недостаточно прав для изменения задачи")

    fields = data.model_dump(exclude_unset=True)
    assignee_ids = fields.pop("assignee_ids", None)

    old_status = task.status
    old_deadline = task.deadline
    old_assignee_ids = {a.id for a in task.assignees}

    for key, value in fields.items():
        setattr(task, key, value)

    if assignee_ids is not None:
        task.assignees = _resolve_assignees(db, assignee_ids)

    # Отметка завершения
    if task.status == TaskStatus.done and old_status != TaskStatus.done:
        task.completed_at = now_msk()
    if task.status != TaskStatus.done:
        task.completed_at = None

    # Если дедлайн сдвинули — сбросим метку уведомления, чтобы пересчитать
    if "deadline" in fields and task.deadline != old_deadline:
        task.last_notified_day = None

    db.commit()
    db.refresh(task)

    # Уведомить новых ответственных (если список изменился)
    if assignee_ids is not None:
        added = [a for a in task.assignees if a.id not in old_assignee_ids and a.id != user.id]
        if added:
            text = (
                f"Вам назначена задача: «{task.title}».\n"
                f"Проект: {task.project.name}. "
                f"Дедлайн: {task.deadline.isoformat() if task.deadline else 'не указан'}."
            )
            from ..models import NotificationType

            for a in added:
                notify_user(db, a, NotificationType.task_assigned, text, task.id,
                            email_subject="CRM: новая задача")

    return task_detail_dict(task)


@router.delete("/{task_id}", status_code=204)
def delete_task(task_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    if not can_delete(task, user):
        raise HTTPException(status_code=403, detail="Удалить задачу может только создатель или начальник")
    # удалить файлы с диска
    for att in task.attachments:
        try:
            Path(att.path).unlink(missing_ok=True)
        except Exception:
            pass
    db.delete(task)
    db.commit()


# ---------- Комментарии ----------
@router.post("/{task_id}/comments", response_model=CommentOut, status_code=201)
def add_comment(
    task_id: int,
    data: CommentCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    if not can_comment(task, user):
        raise HTTPException(
            status_code=403,
            detail="Комментировать могут только ответственные, создатель или начальник",
        )
    comment = Comment(task_id=task_id, author_id=user.id, text=data.text)
    db.add(comment)
    db.commit()
    db.refresh(comment)
    return comment


# ---------- Вложения ----------
@router.post("/{task_id}/attachments", response_model=TaskDetail, status_code=201)
def upload_attachment(
    task_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    if not can_edit(task, user):
        raise HTTPException(status_code=403, detail="Недостаточно прав для прикрепления файла")

    content = file.file.read()
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail="Файл больше 20 МБ")

    safe_name = f"{uuid.uuid4().hex}_{file.filename}"
    dest = settings.data_path / "uploads" / safe_name
    dest.write_bytes(content)

    att = Attachment(
        task_id=task_id,
        filename=file.filename or safe_name,
        path=str(dest),
        size=len(content),
    )
    db.add(att)
    db.commit()
    db.refresh(task)
    return task_detail_dict(task)


@router.get("/attachments/{attachment_id}/download")
def download_attachment(
    attachment_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    att = db.get(Attachment, attachment_id)
    if not att or not Path(att.path).exists():
        raise HTTPException(status_code=404, detail="Файл не найден")
    return FileResponse(att.path, filename=att.filename)
