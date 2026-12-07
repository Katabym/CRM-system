"""Контрагенты: карточки, направления, статусы, Telegram, документы, задачи."""
from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import settings
from ..constants import CONTRACTOR_DIRECTIONS, CONTRACTOR_STATUSES
from ..database import get_db
from ..deps import can_delete_reference, get_current_user
from ..models import (
    Contractor,
    ContractorDirection,
    ContractorStatus,
    Document,
    Folder,
    Task,
    TaskContractor,
    User,
)
from ..schemas import (
    ContractorCreate,
    ContractorOut,
    ContractorUpdate,
    DocumentOut,
    TaskListItem,
)

router = APIRouter(prefix="/api/contractors", tags=["contractors"])

PARENT_FOLDER_NAME = "Контрагенты"


# ---------------------------------------------------------------------------
# Служебное
# ---------------------------------------------------------------------------

def _sync_directions(db: Session, contractor: Contractor, directions: list[str] | None) -> None:
    if directions is None:
        return
    allowed = [d for d in directions if d in CONTRACTOR_DIRECTIONS]
    contractor.directions = [ContractorDirection(direction=d) for d in dict.fromkeys(allowed)]


def _ensure_folder(db: Session, contractor: Contractor) -> None:
    """Папка контрагента в Хранилище: «Контрагенты / <Наименование>»."""
    parent = db.scalar(
        select(Folder).where(Folder.name == PARENT_FOLDER_NAME, Folder.parent_id.is_(None))
    )
    if not parent:
        parent = Folder(name=PARENT_FOLDER_NAME)
        db.add(parent)
        db.flush()

    folder = db.get(Folder, contractor.folder_id) if contractor.folder_id else None
    if folder:
        folder.name = contractor.name
        folder.parent_id = parent.id
    else:
        folder = Folder(name=contractor.name, parent_id=parent.id)
        db.add(folder)
        db.flush()
        contractor.folder_id = folder.id


def _out(db: Session, c: Contractor) -> ContractorOut:
    documents = db.scalar(select(func.count(Document.id)).where(Document.contractor_id == c.id)) or 0
    tasks = db.scalar(
        select(func.count(TaskContractor.task_id)).where(TaskContractor.contractor_id == c.id)
    ) or 0
    order = {d: i for i, d in enumerate(CONTRACTOR_DIRECTIONS)}
    directions = sorted(
        (d.direction for d in c.directions), key=lambda d: (order.get(d, 999), d)
    )
    return ContractorOut(
        id=c.id,
        name=c.name,
        identifiers=c.identifiers or "",
        contacts=c.contacts or "",
        address=c.address or "",
        phone=c.phone or "",
        email=c.email or "",
        comments=c.comments or "",
        obligations=c.obligations or "",
        status=c.status,
        telegram_chat_id=c.telegram_chat_id,
        folder_id=c.folder_id,
        directions=directions,
        documents_count=documents,
        tasks_count=tasks,
        created_at=c.created_at,
    )


# ---------------------------------------------------------------------------
# Справочник направлений и статусов
# ---------------------------------------------------------------------------

@router.get("/meta")
def meta(user: User = Depends(get_current_user)):
    return {"directions": CONTRACTOR_DIRECTIONS, "statuses": CONTRACTOR_STATUSES}


# ---------------------------------------------------------------------------
# Привязка Telegram (публичный вызов из бота)
# ---------------------------------------------------------------------------

@router.post("/bot-link")
def bot_link(payload: dict, db: Session = Depends(get_db)):
    code = (payload.get("code") or "").strip()
    chat_id = str(payload.get("chat_id") or "").strip()
    if not code or not chat_id:
        raise HTTPException(status_code=400, detail="Нужны code и chat_id")
    contractor = db.scalar(select(Contractor).where(Contractor.telegram_link_code == code))
    if not contractor:
        raise HTTPException(status_code=404, detail="Код не найден")
    contractor.telegram_chat_id = chat_id
    contractor.telegram_link_code = None
    db.commit()
    return {"contractor_id": contractor.id, "name": contractor.name}


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------

@router.get("", response_model=list[ContractorOut])
def list_contractors(
    q: str | None = Query(None, description="поиск по названию, ИНН, контактам"),
    direction: list[str] | None = Query(None),
    status: list[ContractorStatus] | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(Contractor)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            or_(
                Contractor.name.ilike(like),
                Contractor.identifiers.ilike(like),
                Contractor.contacts.ilike(like),
            )
        )
    if direction:
        stmt = stmt.where(
            Contractor.id.in_(
                select(ContractorDirection.contractor_id).where(
                    ContractorDirection.direction.in_(direction)
                )
            )
        )
    if status:
        stmt = stmt.where(Contractor.status.in_(status))
    stmt = stmt.order_by(Contractor.name)
    return [_out(db, c) for c in db.scalars(stmt).unique().all()]


@router.post("", response_model=ContractorOut, status_code=201)
def create_contractor(
    data: ContractorCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    contractor = Contractor(
        name=data.name.strip(),
        identifiers=data.identifiers,
        contacts=data.contacts,
        address=data.address,
        phone=data.phone,
        email=data.email,
        comments=data.comments,
        obligations=data.obligations,
        status=data.status,
        created_by=user.id,
    )
    _sync_directions(db, contractor, data.directions)
    db.add(contractor)
    db.flush()
    _ensure_folder(db, contractor)
    db.commit()
    db.refresh(contractor)
    return _out(db, contractor)


@router.get("/{contractor_id}", response_model=ContractorOut)
def get_contractor(
    contractor_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    contractor = db.get(Contractor, contractor_id)
    if not contractor:
        raise HTTPException(status_code=404, detail="Контрагент не найден")
    return _out(db, contractor)


@router.patch("/{contractor_id}", response_model=ContractorOut)
def update_contractor(
    contractor_id: int,
    data: ContractorUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    contractor = db.get(Contractor, contractor_id)
    if not contractor:
        raise HTTPException(status_code=404, detail="Контрагент не найден")
    fields = data.model_dump(exclude_unset=True)
    directions = fields.pop("directions", None)
    if "name" in fields and fields["name"]:
        fields["name"] = fields["name"].strip()
    for key, value in fields.items():
        setattr(contractor, key, value)
    _sync_directions(db, contractor, directions)
    if "name" in fields:
        _ensure_folder(db, contractor)
    db.commit()
    db.refresh(contractor)
    return _out(db, contractor)


@router.delete("/{contractor_id}", status_code=204)
def delete_contractor(
    contractor_id: int,
    force: bool = Query(False, description="удалить даже если привязан к задачам"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    contractor = db.get(Contractor, contractor_id)
    if not contractor:
        raise HTTPException(status_code=404, detail="Контрагент не найден")
    if not can_delete_reference(user):
        raise HTTPException(status_code=403, detail="Недостаточно прав для удаления контрагента")

    links = db.scalar(
        select(func.count(TaskContractor.task_id)).where(TaskContractor.contractor_id == contractor_id)
    ) or 0
    if links and not force:
        raise HTTPException(
            status_code=400,
            detail=f"Контрагент привязан к задачам: {links}. Повторите с force=1 для удаления.",
        )
    db.execute(
        TaskContractor.__table__.delete().where(TaskContractor.contractor_id == contractor_id)
    )
    db.delete(contractor)
    db.commit()


# ---------------------------------------------------------------------------
# Telegram
# ---------------------------------------------------------------------------

@router.post("/{contractor_id}/telegram-link")
def telegram_link(
    contractor_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    contractor = db.get(Contractor, contractor_id)
    if not contractor:
        raise HTTPException(status_code=404, detail="Контрагент не найден")
    code = secrets.token_urlsafe(9)
    contractor.telegram_link_code = code
    db.commit()

    bot_username = None
    token = settings.telegram_bot_token
    if token:
        try:
            import httpx

            kwargs: dict = {"timeout": 10}
            if settings.telegram_proxy:
                kwargs["proxy"] = settings.telegram_proxy
            resp = httpx.get(f"https://api.telegram.org/bot{token}/getMe", **kwargs)
            if resp.status_code == 200:
                bot_username = resp.json().get("result", {}).get("username")
        except Exception:  # noqa: BLE001
            bot_username = None
    return {
        "code": code,
        "bot_username": bot_username,
        "link": f"https://t.me/{bot_username}?start=c_{code}" if bot_username else None,
        "instructions": (
            "Отправьте контрагенту ссылку ниже: он откроет бота и нажмёт «Start», "
            "после этого чат привяжется к карточке. Или впишите chat_id вручную."
        ),
    }


@router.post("/{contractor_id}/telegram-chat")
def set_telegram_chat(
    contractor_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    contractor = db.get(Contractor, contractor_id)
    if not contractor:
        raise HTTPException(status_code=404, detail="Контрагент не найден")
    chat_id = str(payload.get("chat_id") or "").strip()
    contractor.telegram_chat_id = chat_id or None
    db.commit()
    return {"ok": True, "telegram_chat_id": contractor.telegram_chat_id}


# ---------------------------------------------------------------------------
# Документы и задачи контрагента
# ---------------------------------------------------------------------------

@router.get("/{contractor_id}/documents", response_model=list[DocumentOut])
def contractor_documents(
    contractor_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    contractor = db.get(Contractor, contractor_id)
    if not contractor:
        raise HTTPException(status_code=404, detail="Контрагент не найден")
    return db.scalars(
        select(Document).where(Document.contractor_id == contractor_id).order_by(Document.created_at.desc())
    ).all()


@router.get("/{contractor_id}/tasks", response_model=list[TaskListItem])
def contractor_tasks(
    contractor_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    contractor = db.get(Contractor, contractor_id)
    if not contractor:
        raise HTTPException(status_code=404, detail="Контрагент не найден")
    task_ids = select(TaskContractor.task_id).where(TaskContractor.contractor_id == contractor_id)
    stmt = select(Task).where(Task.id.in_(task_ids)).order_by(Task.created_at.desc())
    if user.role not in ("boss", "manager", "admin"):
        stmt = stmt.where(
            or_(Task.creator_id == user.id, Task.assignees.any(User.id == user.id))
        )
    return db.scalars(stmt).unique().all()
