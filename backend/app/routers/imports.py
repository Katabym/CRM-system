"""Импорт/экспорт всех задач и сотрудников (роль Админ)."""
from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import require_role
from ..models import Project, Role, User
from ..services.xlsx_io import export_employees_to_xlsx, export_tasks_to_xlsx, import_tasks_from_xlsx

router = APIRouter(prefix="/api/import", tags=["import"])


def _default_project(db: Session) -> Project:
    project = db.scalar(select(Project).where(Project.is_default.is_(True)))
    if project is None:
        project = db.scalar(select(Project).order_by(Project.id))
    if project is None:
        project = Project(name="Общие", is_default=True)
        db.add(project)
        db.commit()
        db.refresh(project)
    return project


@router.post("/tasks")
def import_tasks(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(require_role(Role.admin)),
):
    if not file.filename.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(status_code=400, detail="Нужен файл .xlsx")
    dest = settings.data_path / "uploads" / f"import_{uuid.uuid4().hex[:8]}_{file.filename}"
    dest.write_bytes(file.file.read())
    try:
        result = import_tasks_from_xlsx(db, dest, _default_project(db), user)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Ошибка импорта: {exc}") from exc
    return result


@router.get("/tasks-export")
def export_all_tasks(db: Session = Depends(get_db), user: User = Depends(require_role(Role.admin))):
    tasks = db.scalars(select(Project)).unique().all()  # noqa: F841
    from ..models import Task
    all_tasks = db.scalars(select(Task).order_by(Task.created_at)).unique().all()
    fname = f"all_tasks_{uuid.uuid4().hex[:6]}.xlsx"
    path = settings.data_path / "exports" / fname
    export_tasks_to_xlsx(db, all_tasks, path, title="Все задачи")
    return FileResponse(path, filename="all_tasks.xlsx")


@router.get("/employees-export")
def export_all_employees(db: Session = Depends(get_db), user: User = Depends(require_role(Role.admin))):
    fname = f"employees_{uuid.uuid4().hex[:6]}.xlsx"
    path = settings.data_path / "exports" / fname
    export_employees_to_xlsx(db, path)
    return FileResponse(path, filename="employees.xlsx")
