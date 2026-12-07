"""Шаблоны писем."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import can_delete_reference, get_current_user
from ..models import MessageTemplate, Task, User
from ..schemas import TemplateCreate, TemplateOut, TemplateUpdate
from ..services.templating import VARIABLES, known_keys

router = APIRouter(prefix="/api/templates", tags=["templates"])


def _out(db: Session, tpl: MessageTemplate) -> TemplateOut:
    used = db.scalar(
        select(func.count(Task.id)).where(Task.mailing_template_id == tpl.id)
    ) or 0
    return TemplateOut(
        id=tpl.id,
        name=tpl.name,
        channel=tpl.channel,
        subject=tpl.subject or "",
        body=tpl.body or "",
        updated_at=tpl.updated_at,
        used_in_tasks=used,
    )


@router.get("/meta")
def meta(user: User = Depends(get_current_user)):
    return {"variables": [{"key": k, "hint": h} for k, h in VARIABLES], "keys": known_keys()}


@router.get("", response_model=list[TemplateOut])
def list_templates(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    templates = db.scalars(select(MessageTemplate).order_by(MessageTemplate.name)).all()
    return [_out(db, t) for t in templates]


@router.post("", response_model=TemplateOut, status_code=201)
def create_template(
    data: TemplateCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    tpl = MessageTemplate(
        name=data.name.strip(),
        channel=data.channel,
        subject=data.subject,
        body=data.body,
        created_by=user.id,
    )
    db.add(tpl)
    db.commit()
    db.refresh(tpl)
    return _out(db, tpl)


@router.get("/{template_id}", response_model=TemplateOut)
def get_template(
    template_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    tpl = db.get(MessageTemplate, template_id)
    if not tpl:
        raise HTTPException(status_code=404, detail="Шаблон не найден")
    return _out(db, tpl)


@router.patch("/{template_id}", response_model=TemplateOut)
def update_template(
    template_id: int,
    data: TemplateUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    tpl = db.get(MessageTemplate, template_id)
    if not tpl:
        raise HTTPException(status_code=404, detail="Шаблон не найден")
    fields = data.model_dump(exclude_unset=True)
    if "name" in fields and fields["name"]:
        fields["name"] = fields["name"].strip()
    for key, value in fields.items():
        setattr(tpl, key, value)
    db.commit()
    db.refresh(tpl)
    return _out(db, tpl)


@router.delete("/{template_id}", status_code=204)
def delete_template(
    template_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    tpl = db.get(MessageTemplate, template_id)
    if not tpl:
        raise HTTPException(status_code=404, detail="Шаблон не найден")
    if not can_delete_reference(user):
        raise HTTPException(status_code=403, detail="Недостаточно прав для удаления шаблона")
    used = db.scalar(select(func.count(Task.id)).where(Task.mailing_template_id == template_id)) or 0
    if used:
        raise HTTPException(
            status_code=400,
            detail=f"Шаблон используется в задачах: {used}. Удаление невозможно.",
        )
    db.delete(tpl)
    db.commit()
