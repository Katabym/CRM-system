"""Выгрузка задач в xlsx: за текущий месяц и за произвольный период."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import require_role
from ..models import ExportRecord, Role, Task, User
from ..schemas import ExportOut, PeriodIn
from ..services.xlsx_io import export_tasks_to_xlsx
from ..timeutil import today_msk

router = APIRouter(prefix="/api/exports", tags=["exports"])


def _range_to_dates(date_from: date, date_to: date) -> tuple[datetime, datetime]:
    return (
        datetime.combine(date_from, datetime.min.time()),
        datetime.combine(date_to, datetime.max.time()),
    )


def _tasks_in_range(db: Session, date_from: date, date_to: date) -> list[Task]:
    lo, hi = _range_to_dates(date_from, date_to)
    return db.scalars(
        select(Task).where(Task.created_at >= lo, Task.created_at <= hi).order_by(Task.created_at)
    ).unique().all()


@router.get("", response_model=list[ExportOut])
def list_exports(db: Session = Depends(get_db), user: User = Depends(require_role(Role.boss))):
    return db.scalars(
        select(ExportRecord).order_by(ExportRecord.created_at.desc())
    ).all()


def _make_export(db: Session, user: User, date_from: date, date_to: date, kind: str) -> ExportRecord:
    tasks = _tasks_in_range(db, date_from, date_to)
    fname = f"export_{kind}_{date_from.isoformat()}_{date_to.isoformat()}_{uuid.uuid4().hex[:6]}.xlsx"
    path = settings.data_path / "exports" / fname
    export_tasks_to_xlsx(db, tasks, path, title=f"Выгрузка {date_from}—{date_to}")
    rec = ExportRecord(
        requested_by=user.id,
        kind=kind,
        period_from=date_from,
        period_to=date_to,
        filename=fname,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return rec


@router.post("/current-month", response_model=ExportOut)
def export_current_month(db: Session = Depends(get_db), user: User = Depends(require_role(Role.boss))):
    today = today_msk()
    start = date(today.year, today.month, 1)
    return _make_export(db, user, start, today, "month")


@router.post("/period", response_model=ExportOut)
def export_period(
    data: PeriodIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_role(Role.boss)),
):
    return _make_export(db, user, data.date_from, data.date_to, "period")


@router.get("/{export_id}/download")
def download_export(
    export_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_role(Role.boss)),
):
    rec = db.get(ExportRecord, export_id)
    if not rec:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Выгрузка не найдена")
    path = settings.data_path / "exports" / rec.filename
    return FileResponse(path, filename=rec.filename)
