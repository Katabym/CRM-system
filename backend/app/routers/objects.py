"""Карточка объекта проекта (общая информация и аренда)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, is_management, require_management
from ..models import Contractor, Project, ProjectObject, User
from ..schemas import ProjectObjectIn, ProjectObjectOut

router = APIRouter(prefix="/api/projects", tags=["project-object"])

EMPTY_STATUS = ""


def _get_or_none(db: Session, project_id: int) -> ProjectObject | None:
    return db.scalar(select(ProjectObject).where(ProjectObject.project_id == project_id))


def _out(db: Session, project_id: int, obj: ProjectObject | None) -> ProjectObjectOut:
    if not obj:
        return ProjectObjectOut(project_id=project_id)
    data = ProjectObjectOut.model_validate(obj)
    data.statuses = [s for s in (obj.status_list or "").split(";") if s]
    if obj.tenant_contractor_id:
        tenant = db.get(Contractor, obj.tenant_contractor_id)
        if tenant:
            from ..schemas import ContractorShort

            data.tenant = ContractorShort.model_validate(tenant)
    return data


@router.get("/{project_id}/object", response_model=ProjectObjectOut)
def get_object(
    project_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    if not db.get(Project, project_id):
        raise HTTPException(status_code=404, detail="Проект не найден")
    return _out(db, project_id, _get_or_none(db, project_id))


@router.put("/{project_id}/object", response_model=ProjectObjectOut)
def save_object(
    project_id: int,
    data: ProjectObjectIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_management),
):
    if not db.get(Project, project_id):
        raise HTTPException(status_code=404, detail="Проект не найден")

    obj = _get_or_none(db, project_id)
    if not obj:
        obj = ProjectObject(project_id=project_id)
        db.add(obj)
        db.flush()

    fields = data.model_dump(exclude_unset=True)
    statuses = fields.pop("statuses", None)
    for key, value in fields.items():
        setattr(obj, key, value)
    if statuses is not None:
        obj.status_list = ";".join([s for s in statuses if s])

    db.commit()
    db.refresh(obj)
    return _out(db, project_id, obj)
