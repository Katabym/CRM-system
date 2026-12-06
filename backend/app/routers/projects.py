"""Проекты."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require_role
from ..models import Project, Role, User
from ..schemas import ProjectCreate, ProjectOut

router = APIRouter(prefix="/api/projects", tags=["projects"])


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
    user: User = Depends(require_role(Role.boss)),
):
    exists = db.scalar(select(Project).where(Project.name == data.name))
    if exists:
        raise HTTPException(status_code=409, detail="Проект с таким названием уже существует")
    project = Project(name=data.name)
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@router.delete("/{project_id}", status_code=204)
def delete_project(
    project_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_role(Role.admin)),
):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Проект не найден")
    if project.is_default:
        raise HTTPException(status_code=400, detail="Нельзя удалить проект по умолчанию")
    db.delete(project)
    db.commit()
