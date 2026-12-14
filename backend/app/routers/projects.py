"""Проекты: список, создание, переименование, удаление."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require_management
from ..models import (
    MANAGEMENT_ROLES,
    Document,
    Folder,
    NotificationType,
    Project,
    ProjectObject,
    Task,
    User,
    UserStatus,
)
from ..schemas import ProjectCreate, ProjectOut, ProjectUpdate
from ..services.notifier import notify_users

router = APIRouter(prefix="/api/projects", tags=["projects"])


def _notify_management(db: Session, author: User, text: str) -> None:
    """Сообщить руководству о переименовании/удалении проекта."""
    recipients = db.scalars(
        select(User).where(
            User.role.in_(MANAGEMENT_ROLES),
            User.status == UserStatus.active,
        )
    ).all()
    notify_users(
        db,
        recipients,
        NotificationType.project_changed,
        text,
        task_id=None,
        email_subject="CRM: проект изменён",
        exclude_user_ids=[author.id],
    )


def _root_folder(db: Session, project_id: int) -> Folder | None:
    return db.scalar(
        select(Folder).where(Folder.project_id == project_id, Folder.parent_id.is_(None))
    )


@router.get("", response_model=list[ProjectOut])
def list_projects(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    projects = db.scalars(
        select(Project).order_by(Project.is_default.desc(), Project.name)
    ).all()
    return projects


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(
    data: ProjectCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_management),
):
    name = data.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Введите название проекта")
    exists = db.scalar(select(Project).where(Project.name == name))
    if exists:
        raise HTTPException(status_code=409, detail="Проект с таким названием уже существует")
    project = Project(name=name)
    db.add(project)
    db.flush()
    # корневая папка объекта в хранилище
    db.add(Folder(name=name, parent_id=None, project_id=project.id, created_by=user.id))
    db.commit()
    db.refresh(project)
    return project


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: int,
    data: ProjectUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_management),
):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Проект не найден")
    name = data.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Введите название проекта")
    if name == project.name:
        return project
    exists = db.scalar(
        select(Project).where(Project.name == name, Project.id != project_id)
    )
    if exists:
        raise HTTPException(status_code=409, detail="Проект с таким названием уже существует")

    old_name = project.name
    project.name = name
    # синхронно переименовываем корневую папку объекта
    folder = _root_folder(db, project.id)
    if folder:
        folder.name = name
    db.commit()
    db.refresh(project)

    _notify_management(db, user, f"Проект «{old_name}» переименован в «{name}» ({user.full_name}).")
    return project


@router.delete("/{project_id}", status_code=204)
def delete_project(
    project_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_management),
):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Проект не найден")
    if project.is_default:
        raise HTTPException(status_code=400, detail="Нельзя удалить проект по умолчанию")

    tasks_count = db.scalar(
        select(func.count(Task.id)).where(Task.project_id == project_id)
    ) or 0
    if tasks_count:
        raise HTTPException(
            status_code=400,
            detail=(
                f"В проекте {tasks_count} задач(и) — удалить проект можно только без задач. "
                "Перенесите или удалите задачи, затем повторите."
            ),
        )

    name = project.name

    # документы хранилища остаются, лишь отвязываются от проекта
    db.execute(
        update(Document).where(Document.project_id == project_id).values(project_id=None)
    )
    # корневая папка: пустую удаляем, непустую оставляем как обычную папку
    folder = _root_folder(db, project_id)
    if folder:
        docs_in_folder = db.scalar(
            select(func.count(Document.id)).where(Document.folder_id == folder.id)
        ) or 0
        child_folders = db.scalar(
            select(func.count(Folder.id)).where(Folder.parent_id == folder.id)
        ) or 0
        if docs_in_folder or child_folders:
            folder.project_id = None
        else:
            db.delete(folder)
            db.flush()
    # карточка объекта
    obj = db.scalar(select(ProjectObject).where(ProjectObject.project_id == project_id))
    if obj:
        db.delete(obj)
        db.flush()

    db.delete(project)
    db.commit()

    _notify_management(db, user, f"Проект «{name}» удалён ({user.full_name}).")
