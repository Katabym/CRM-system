"""Инструменты агента: только чтение данных CRM.

Все функции исполняются с правами пользователя и ничего не изменяют.
Удаление и редактирование задач/документов недоступны.
"""
from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import settings
from ..deps import is_management
from ..models import (
    STATUS_LABELS_RU,
    TAG_LABELS_RU,
    Contractor,
    Document,
    Folder,
    Message,
    Project,
    ProjectObject,
    Task,
    TaskContractor,
    User,
)
from . import doc_text
from .storage_files import resolve_stored

MAX_TEXT = 3000

TOOLS_SCHEMA: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "search_tasks",
            "description": (
                "Найти задачи CRM по словам из названия, сути или реализации. "
                "Возвращает id, название, статус, дедлайн, ответственных, проект."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Поисковая фраза"},
                    "limit": {"type": "integer", "description": "Сколько вернуть (1–10)"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_task",
            "description": (
                "Полная карточка задачи по id: суть, реализация, дедлайн, ответственные, "
                "контрагенты, документы, комментарии, история изменений."
            ),
            "parameters": {
                "type": "object",
                "properties": {"task_id": {"type": "integer", "description": "id задачи"}},
                "required": ["task_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_contractors",
            "description": "Найти контрагентов по названию, ИНН/реквизитам или контактным лицам.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Название или реквизиты"},
                    "limit": {"type": "integer", "description": "Сколько вернуть (1–10)"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_contractor",
            "description": "Карточка контрагента по id: реквизиты, контакты, адрес, обязательства, документы и задачи.",
            "parameters": {
                "type": "object",
                "properties": {"contractor_id": {"type": "integer", "description": "id контрагента"}},
                "required": ["contractor_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_documents",
            "description": "Найти документы в Хранилище по названию или описанию.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Название или описание файла"},
                    "limit": {"type": "integer", "description": "Сколько вернуть (1–10)"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_document",
            "description": "Прочитать текст документа из Хранилища по id (PDF, DOCX, XLSX, TXT, CSV, MD).",
            "parameters": {
                "type": "object",
                "properties": {"document_id": {"type": "integer", "description": "id документа"}},
                "required": ["document_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_project_object",
            "description": "Карточка объекта проекта: адрес, вид, площадь, статус, собственник и др.",
            "parameters": {
                "type": "object",
                "properties": {"project_id": {"type": "integer", "description": "id проекта"}},
                "required": ["project_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_messages",
            "description": "Найти письма в журнале отправки по получателю, теме или тексту.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Получатель, тема или текст"},
                    "limit": {"type": "integer", "description": "Сколько вернуть (1–10)"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_projects",
            "description": "Список проектов CRM (id и название).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]


def _clip(text, limit: int = MAX_TEXT) -> str:
    value = str(text or "")
    if len(value) <= limit:
        return value
    return value[:limit].rstrip() + "…"


def _limit(value, default: int = 10) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(1, min(number, default))


def _task_brief(task: Task) -> dict:
    return {
        "id": task.id,
        "title": task.title,
        "status": STATUS_LABELS_RU.get(task.status, str(task.status)),
        "period": TAG_LABELS_RU.get(task.tag, str(task.tag)),
        "deadline": task.deadline.isoformat() if task.deadline else None,
        "project": task.project.name if task.project else None,
        "assignees": [a.full_name for a in task.assignees],
        "creator": task.creator.full_name if task.creator else None,
        "created_at": task.created_at.strftime("%d.%m.%Y %H:%M") if task.created_at else None,
    }


def _own_tasks_only(stmt, user: User):
    if is_management(user):
        return stmt
    return stmt.where(or_(Task.creator_id == user.id, Task.assignees.any(User.id == user.id)))


# ---------------------------------------------------------------------------
# Инструменты
# ---------------------------------------------------------------------------

def _search_tasks(db: Session, user: User, args: dict) -> dict:
    query = str(args.get("query") or "").strip()
    limit = _limit(args.get("limit"))
    stmt = select(Task)
    if query:
        like = f"%{query}%"
        words = [w for w in query.split() if len(w) >= 3]
        conditions = [
            Task.title.ilike(like),
            Task.description.ilike(like),
            Task.stages.ilike(like),
        ]
        for word in words:
            wl = f"%{word}%"
            conditions += [Task.title.ilike(wl), Task.description.ilike(wl), Task.stages.ilike(wl)]
        stmt = stmt.where(or_(*conditions))
    stmt = _own_tasks_only(stmt, user)
    stmt = stmt.order_by(Task.created_at.desc()).limit(limit)
    tasks = db.scalars(stmt).unique().all()
    return {"found": len(tasks), "tasks": [_task_brief(t) for t in tasks]}


def _get_task(db: Session, user: User, args: dict) -> dict:
    try:
        task_id = int(args.get("task_id"))
    except (TypeError, ValueError):
        return {"error": "Нужен числовой task_id"}
    task = db.get(Task, task_id)
    if not task:
        return {"error": "Задача не найдена"}
    data = _task_brief(task)
    data.update(
        {
            "description": _clip(task.description),
            "stages": _clip(task.stages, 6000),
            "initiator_comment": _clip(task.initiator_comment),
            "contractors": [c.name for c in task.contractors],
            "documents": [{"id": d.id, "filename": d.filename} for d in task.documents],
            "comments": [
                {
                    "author": c.author.full_name if c.author else "—",
                    "created_at": c.created_at.strftime("%d.%m.%Y %H:%M") if c.created_at else "",
                    "text": _clip(c.text, 1000),
                }
                for c in sorted(task.comments, key=lambda c: c.created_at)[-15:]
            ],
            "revisions": [
                {
                    "created_at": r.created_at.strftime("%d.%m.%Y %H:%M") if r.created_at else "",
                    "author": r.author.full_name if r.author else "—",
                    "field": r.label,
                    "old": _clip(r.old_value, 800),
                    "new": _clip(r.new_value, 800),
                }
                for r in sorted(
                    task.revisions, key=lambda r: (r.created_at, r.id), reverse=True
                )[:20]
            ],
        }
    )
    return data


def _search_contractors(db: Session, user: User, args: dict) -> dict:
    query = str(args.get("query") or "").strip()
    limit = _limit(args.get("limit"))
    stmt = select(Contractor)
    if query:
        like = f"%{query}%"
        stmt = stmt.where(
            or_(
                Contractor.name.ilike(like),
                Contractor.identifiers.ilike(like),
                Contractor.contacts.ilike(like),
            )
        )
    stmt = stmt.order_by(Contractor.name).limit(limit)
    items = db.scalars(stmt).unique().all()
    return {
        "found": len(items),
        "contractors": [
            {
                "id": c.id,
                "name": c.name,
                "status": c.status.value if hasattr(c.status, "value") else str(c.status),
                "directions": [d.direction for d in c.directions],
                "identifiers": _clip(c.identifiers, 300),
            }
            for c in items
        ],
    }


def _get_contractor(db: Session, user: User, args: dict) -> dict:
    try:
        contractor_id = int(args.get("contractor_id"))
    except (TypeError, ValueError):
        return {"error": "Нужен числовой contractor_id"}
    c = db.get(Contractor, contractor_id)
    if not c:
        return {"error": "Контрагент не найден"}
    docs = db.scalars(
        select(Document).where(Document.contractor_id == contractor_id).order_by(Document.id)
    ).all()
    task_ids = select(TaskContractor.task_id).where(
        TaskContractor.contractor_id == contractor_id
    )
    tasks = db.scalars(
        select(Task).where(Task.id.in_(task_ids)).order_by(Task.created_at.desc()).limit(10)
    ).unique().all()
    return {
        "id": c.id,
        "name": c.name,
        "identifiers": _clip(c.identifiers, 1000),
        "contacts": _clip(c.contacts, 1000),
        "address": _clip(c.address, 500),
        "phone": c.phone or "",
        "email": c.email or "",
        "comments": _clip(c.comments, 1500),
        "obligations": _clip(c.obligations, 1500),
        "status": c.status.value if hasattr(c.status, "value") else str(c.status),
        "directions": [d.direction for d in c.directions],
        "documents": [{"id": d.id, "filename": d.filename} for d in docs],
        "tasks": [_task_brief(t) for t in tasks],
    }


def _search_documents(db: Session, user: User, args: dict) -> dict:
    query = str(args.get("query") or "").strip()
    limit = _limit(args.get("limit"))
    stmt = select(Document)
    if query:
        like = f"%{query}%"
        stmt = stmt.where(or_(Document.filename.ilike(like), Document.description.ilike(like)))
    stmt = stmt.order_by(Document.created_at.desc()).limit(limit)
    docs = db.scalars(stmt).all()
    folder_names = {
        f.id: f.name for f in db.scalars(select(Folder)).all()
    }
    return {
        "found": len(docs),
        "documents": [
            {
                "id": d.id,
                "filename": d.filename,
                "folder": folder_names.get(d.folder_id),
                "description": _clip(d.description, 300),
                "size": d.size,
                "created_at": d.created_at.strftime("%d.%m.%Y %H:%M") if d.created_at else "",
            }
            for d in docs
        ],
    }


def _read_document(db: Session, user: User, args: dict) -> dict:
    try:
        document_id = int(args.get("document_id"))
    except (TypeError, ValueError):
        return {"error": "Нужен числовой document_id"}
    doc = db.get(Document, document_id)
    if not doc:
        return {"error": "Документ не найден"}
    path = resolve_stored(doc)
    if not path:
        return {"error": "Файл не найден на диске", "filename": doc.filename}
    text = (doc_text.extract_text(path) or "").strip()
    limit = max(1000, int(settings.llm_max_doc_chars))
    truncated = len(text) > limit
    return {
        "id": doc.id,
        "filename": doc.filename,
        "description": _clip(doc.description, 500),
        "text": _clip(text, limit) if text else "",
        "truncated": truncated,
        "note": "" if text else "Текст не извлечён (возможно, скан без текстового слоя).",
    }


def _get_project_object(db: Session, user: User, args: dict) -> dict:
    try:
        project_id = int(args.get("project_id"))
    except (TypeError, ValueError):
        return {"error": "Нужен числовой project_id"}
    project = db.get(Project, project_id)
    if not project:
        return {"error": "Проект не найден"}
    obj = db.scalar(select(ProjectObject).where(ProjectObject.project_id == project_id))
    if not obj:
        return {"project_id": project.id, "project": project.name, "object": None}
    return {
        "project_id": project.id,
        "project": project.name,
        "object": {
            "address": obj.address or "",
            "kind": obj.kind or "",
            "area": obj.area,
            "condition": obj.condition or "",
            "statuses": [s for s in (obj.status_list or "").split(";") if s],
            "management": obj.management or "",
            "owner": obj.owner or "",
            "purchase_date": obj.purchase_date.isoformat() if obj.purchase_date else None,
            "purchase_price": obj.purchase_price,
            "market_price": obj.market_price,
            "cadastral_price": obj.cadastral_price,
            "cadastral_number": obj.cadastral_number or "",
            "tenants": [],
            "contract_details": obj.contract_details or "",
            "op_size": obj.op_size or "",
            "ap_size": obj.ap_size or "",
            "ap_payment_term": obj.ap_payment_term or "",
            "ap_indexation": obj.ap_indexation or "",
            "maintenance": obj.maintenance or "",
            "utilities": obj.utilities or "",
            "insurance": obj.insurance or "",
            "inspection_conditions": obj.inspection_conditions or "",
        },
    }


def _search_messages(db: Session, user: User, args: dict) -> dict:
    query = str(args.get("query") or "").strip()
    limit = _limit(args.get("limit"))
    stmt = select(Message)
    if query:
        like = f"%{query}%"
        stmt = stmt.where(
            or_(
                Message.recipient.ilike(like),
                Message.subject.ilike(like),
                Message.body.ilike(like),
            )
        )
    stmt = stmt.order_by(Message.created_at.desc()).limit(limit)
    items = db.scalars(stmt).all()
    return {
        "found": len(items),
        "messages": [
            {
                "id": m.id,
                "recipient": m.recipient,
                "subject": _clip(m.subject, 300),
                "channel": m.channel,
                "status": m.status.value if hasattr(m.status, "value") else str(m.status),
                "task_id": m.task_id,
                "created_at": m.created_at.strftime("%d.%m.%Y %H:%M") if m.created_at else "",
                "body": _clip(m.body, 800),
            }
            for m in items
        ],
    }


def _list_projects(db: Session, user: User, args: dict) -> dict:
    projects = db.scalars(select(Project).order_by(Project.is_default.desc(), Project.name)).all()
    return {"projects": [{"id": p.id, "name": p.name} for p in projects]}


_HANDLERS = {
    "search_tasks": _search_tasks,
    "get_task": _get_task,
    "search_contractors": _search_contractors,
    "get_contractor": _get_contractor,
    "search_documents": _search_documents,
    "read_document": _read_document,
    "get_project_object": _get_project_object,
    "search_messages": _search_messages,
    "list_projects": _list_projects,
}

# Подписи для интерфейса «Агент посмотрел: …»
_LABELS = {
    "search_tasks": "поиск задач",
    "get_task": "задача",
    "search_contractors": "поиск контрагентов",
    "get_contractor": "контрагент",
    "search_documents": "поиск документов",
    "read_document": "документ",
    "get_project_object": "объект проекта",
    "search_messages": "поиск писем",
    "list_projects": "список проектов",
}


def execute_tool(name: str, args: dict, db: Session, user: User) -> dict:
    """Выполнить инструмент чтения. Ничего не изменяет."""
    handler = _HANDLERS.get(name)
    if not handler:
        return {"error": f"Неизвестный инструмент: {name}"}
    try:
        return handler(db, user, args or {})
    except Exception as exc:  # noqa: BLE001
        return {"error": f"Ошибка инструмента {name}: {exc}"}


def describe_result(name: str, args: dict, result: dict) -> str:
    """Короткая понятная подпись для интерфейса."""
    if not isinstance(result, dict):
        return _LABELS.get(name, name)
    if result.get("error"):
        return f"{_LABELS.get(name, name)}: ошибка"
    if name == "get_task":
        return f"Задача №{result.get('id')} «{_clip(result.get('title'), 80)}»"
    if name == "get_contractor":
        return f"Контрагент «{_clip(result.get('name'), 80)}»"
    if name == "read_document":
        return f"Документ «{_clip(result.get('filename'), 80)}»"
    if name == "get_project_object":
        return f"Объект проекта «{_clip(result.get('project'), 80)}»"
    if name in ("search_tasks", "search_contractors", "search_documents", "search_messages"):
        return f"{_LABELS.get(name, name)}: найдено {result.get('found', 0)}"
    if name == "list_projects":
        return f"список проектов: {len(result.get('projects') or [])}"
    return _LABELS.get(name, name)
