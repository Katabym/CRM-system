"""Задачи: список с фильтрами, детали, создание, обновление, удаление,
комментарии и вложения."""
from __future__ import annotations

import calendar
import json
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
)
from fastapi.responses import FileResponse
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import get_current_user, is_management
from ..models import (
    CLOSED_TASK_STATUSES,
    MANAGEMENT_ROLES,
    RECURRENCE_LABELS_RU,
    STATUS_LABELS_RU,
    TAG_LABELS_RU,
    Attachment,
    Comment,
    Contractor,
    Document,
    NotificationType,
    Project,
    Recurrence,
    Task,
    TaskDocument,
    TaskKind,
    TaskRevision,
    TaskStatus,
    TaskTag,
    User,
    UserStatus,
)
from ..schemas import (
    CommentCreate,
    CommentOut,
    TaskCreate,
    TaskDetail,
    TaskListItem,
    TaskUpdate,
)
from ..services.notifier import notify_users
from ..services.recurrence import first_next_run
from ..services.storage_files import default_task_folder, save_upload
from ..services.task_utils import can_comment, can_delete, can_edit, task_detail_dict
from ..timeutil import now_msk, today_msk

router = APIRouter(prefix="/api/tasks", tags=["tasks"])

MAX_FILE_SIZE = 20 * 1024 * 1024  # 20 МБ

# Готовые варианты фильтра по дедлайну
DEADLINE_PRESETS = ("overdue", "today", "tomorrow", "week", "month", "none")


def _resolve_assignees(db: Session, ids: list[int]) -> list[User]:
    if not ids:
        return []
    users = db.scalars(select(User).where(User.id.in_(ids))).all()
    return list(users)


def _resolve_contractors(db: Session, ids: list[int]) -> list[Contractor]:
    if not ids:
        return []
    return list(db.scalars(select(Contractor).where(Contractor.id.in_(ids))).all())


# ---------------------------------------------------------------------------
# Фильтры
# ---------------------------------------------------------------------------

def _deadline_clause(preset: str, today: date):
    """Условие SQL по готовому варианту дедлайна."""
    if preset == "overdue":
        return and_(
            Task.deadline.is_not(None),
            Task.deadline < today,
            Task.status.notin_(list(CLOSED_TASK_STATUSES)),
        )
    if preset == "today":
        return Task.deadline == today
    if preset == "tomorrow":
        return Task.deadline == today + timedelta(days=1)
    if preset == "week":
        # до конца текущей недели (неделя с понедельника)
        end = today + timedelta(days=6 - today.weekday())
        return and_(Task.deadline.is_not(None), Task.deadline >= today, Task.deadline <= end)
    if preset == "month":
        first = date(today.year, today.month, 1)
        last = date(today.year, today.month, calendar.monthrange(today.year, today.month)[1])
        return and_(Task.deadline.is_not(None), Task.deadline >= first, Task.deadline <= last)
    if preset == "none":
        return Task.deadline.is_(None)
    return None


def _apply_filters(
    stmt,
    *,
    title: str | None = None,
    assignee: str | None = None,
    creator: str | None = None,
    assignee_ids: list[int] | None = None,
    project_ids: list[int] | None = None,
    statuses: list[TaskStatus] | None = None,
    tags: list[TaskTag] | None = None,
    deadlines: list[str] | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
):
    """Разные фильтры складываются через И, значения одного фильтра — через ИЛИ."""
    if title:
        stmt = stmt.where(Task.title.ilike(f"%{title}%"))
    if creator:
        stmt = stmt.where(Task.creator.has(User.full_name.ilike(f"%{creator}%")))
    if assignee:
        stmt = stmt.where(Task.assignees.any(User.full_name.ilike(f"%{assignee}%")))

    if assignee_ids:
        stmt = stmt.where(Task.assignees.any(User.id.in_(assignee_ids)))
    if project_ids:
        stmt = stmt.where(Task.project_id.in_(project_ids))
    if statuses:
        stmt = stmt.where(Task.status.in_(statuses))
    if tags:
        stmt = stmt.where(Task.tag.in_(tags))
    if deadlines:
        today = today_msk()
        clauses = [c for c in (_deadline_clause(p, today) for p in deadlines) if c is not None]
        if clauses:
            stmt = stmt.where(or_(*clauses))

    if date_from:
        stmt = stmt.where(Task.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        stmt = stmt.where(Task.created_at <= datetime.combine(date_to, datetime.max.time()))
    return stmt


# ---------------------------------------------------------------------------
# Список и детали
# ---------------------------------------------------------------------------

@router.get("", response_model=list[TaskListItem])
def list_tasks(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    project_id: list[int] | None = Query(None, description="проект (можно несколько)"),
    scope: str = Query("project", description="project | mine | completed"),
    show_completed: bool = Query(False),
    title: str | None = Query(None),
    assignee: str | None = Query(None),
    creator: str | None = Query(None),
    assignee_id: list[int] | None = Query(None),
    status: list[TaskStatus] | None = Query(None),
    tag: list[TaskTag] | None = Query(None),
    deadline: list[str] | None = Query(None, description="overdue|today|tomorrow|week|month|none"),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
):
    stmt = select(Task)
    manager = is_management(user)

    if project_id:
        stmt = stmt.where(Task.project_id.in_(project_id))

    if scope == "mine" and not manager:
        # свои задачи: где ответственный или создатель
        stmt = stmt.where(
            or_(Task.creator_id == user.id, Task.assignees.any(User.id == user.id))
        )
    elif scope == "completed":
        if not manager:
            stmt = stmt.where(
                or_(Task.creator_id == user.id, Task.assignees.any(User.id == user.id))
            )
        stmt = stmt.where(
            Task.status.in_([TaskStatus.done, TaskStatus.cancelled])
        )

    # Скрытие завершённых (кроме вкладки «Завершённые»)
    # Если статус выбран явно — показываем то, что выбрано.
    if scope != "completed" and not show_completed and not status:
        stmt = stmt.where(Task.status.notin_(list(CLOSED_TASK_STATUSES)))

    stmt = _apply_filters(
        stmt,
        title=title,
        assignee=assignee,
        creator=creator,
        assignee_ids=assignee_id,
        project_ids=None,  # проекты уже отфильтрованы выше
        statuses=status,
        tags=tag,
        deadlines=[d for d in (deadline or []) if d in DEADLINE_PRESETS],
        date_from=date_from,
        date_to=date_to,
    )
    stmt = stmt.order_by(Task.created_at.desc())

    return db.scalars(stmt).unique().all()


@router.get("/{task_id}", response_model=TaskDetail)
def get_task(task_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    return task_detail_dict(task, user)


# ---------------------------------------------------------------------------
# Уведомления
# ---------------------------------------------------------------------------

def _management_users(db: Session) -> list[User]:
    return list(
        db.scalars(
            select(User).where(
                User.role.in_(MANAGEMENT_ROLES),
                User.status == UserStatus.active,
            )
        ).all()
    )


def _notify_new_assignees(db: Session, task: Task, author_id: int, ids: list[int]) -> None:
    text = (
        f"Вам назначена задача: «{task.title}».\n"
        f"Проект: {task.project.name if task.project else '—'}. "
        f"Дедлайн: {task.deadline.isoformat() if task.deadline else 'не указан'}."
    )
    notify_users(
        db,
        [a for a in task.assignees if a.id in ids],
        NotificationType.task_assigned,
        text,
        task.id,
        email_subject="CRM: новая задача",
        exclude_user_ids=[author_id],
    )


def _notify_change(
    db: Session,
    task: Task,
    author: User,
    changes: list[str],
    ntype: NotificationType = NotificationType.task_changed,
    email_subject: str = "CRM: задача изменена",
) -> None:
    """Одно уведомление об изменениях: исполнители + создатель + руководство."""
    if not changes:
        return
    recipients: list[User] = list(task.assignees)
    if task.creator:
        recipients.append(task.creator)
    recipients.extend(_management_users(db))

    if ntype == NotificationType.task_cancelled:
        rest = [c for c in changes if not c.startswith("статус:")]
        text = f"Задача «{task.title}» снята ({author.full_name})."
        if rest:
            text += " Также: " + "; ".join(rest) + "."
    else:
        text = (
            f"Задача «{task.title}» изменена ({author.full_name}): "
            + "; ".join(changes)
            + "."
        )
    notify_users(
        db,
        recipients,
        ntype,
        text,
        task.id,
        email_subject=email_subject,
        exclude_user_ids=[author.id],
    )


# ---------------------------------------------------------------------------
# Создание / изменение / удаление
# ---------------------------------------------------------------------------

REVISION_FIELDS: tuple[str, ...] = (
    "title",
    "description",
    "stages",
    "initiator_comment",
    "status",
    "tag",
    "deadline",
    "assignees",
    "contractors",
    "recurrence",
)


def _recurrence_text(task: Task) -> str:
    if task.recurrence == Recurrence.none:
        return RECURRENCE_LABELS_RU.get(Recurrence.none, "Не повторяется")
    if task.recurrence == Recurrence.interval:
        text = f"Каждые {task.recurrence_days or '?'} дн."
    else:
        text = RECURRENCE_LABELS_RU.get(task.recurrence, task.recurrence.value)
    if not task.recurrence_active:
        text += " (остановлено)"
    return text


def _task_snapshot(task: Task) -> dict[str, str]:
    """Человекочитаемые значения полей для истории изменений."""
    return {
        "title": task.title or "",
        "description": task.description or "",
        "stages": task.stages or "",
        "initiator_comment": task.initiator_comment or "",
        "status": STATUS_LABELS_RU.get(task.status, task.status.value),
        "tag": TAG_LABELS_RU.get(task.tag, task.tag.value),
        "deadline": task.deadline.isoformat() if task.deadline else "",
        "assignees": ", ".join(sorted(a.full_name for a in task.assignees)),
        "contractors": ", ".join(sorted(c.name for c in task.contractors)),
        "recurrence": _recurrence_text(task),
    }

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
        status=TaskStatus.assigned,  # новая задача сразу «Назначено»
        deadline=data.deadline,
        initiator_comment=data.initiator_comment,
        recurrence=data.recurrence,
        recurrence_days=data.recurrence_days,
        kind=data.kind,
        mailing_template_id=data.mailing_template_id,
        mailing_channel=data.mailing_channel or "",
        mailing_source=data.mailing_source or "contractors",
        mailing_recipients=data.mailing_recipients or "",
        mailing_vars=json.dumps(data.mailing_vars, ensure_ascii=False) if data.mailing_vars else "",
    )
    task.assignees = _resolve_assignees(db, data.assignee_ids)
    task.contractors = _resolve_contractors(db, data.contractor_ids)
    db.add(task)
    db.flush()

    if task.recurrence != Recurrence.none:
        task.series_id = task.id
        task.recurrence_active = True
        task.next_run_date = first_next_run(task)
    else:
        task.recurrence_active = False
        task.next_run_date = None

    db.commit()
    db.refresh(task)

    _notify_new_assignees(db, task, user.id, [a.id for a in task.assignees])
    db.refresh(task)
    return task_detail_dict(task, user)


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

    # Редактировать может создатель, любой ответственный или руководство
    if not can_edit(task, user):
        raise HTTPException(status_code=403, detail="Недостаточно прав для изменения задачи")

    fields = data.model_dump(exclude_unset=True)
    assignee_ids = fields.pop("assignee_ids", None)
    contractor_ids = fields.pop("contractor_ids", None)
    rec_active = fields.pop("recurrence_active", None)
    mailing_vars = fields.pop("mailing_vars", None)
    if mailing_vars is not None:
        fields["mailing_vars"] = json.dumps(mailing_vars, ensure_ascii=False) if mailing_vars else ""

    # ---- запоминаем прежние значения для уведомления ----
    old = {
        "title": task.title,
        "description": task.description,
        "stages": task.stages,
        "tag": task.tag,
        "status": task.status,
        "deadline": task.deadline,
        "recurrence": task.recurrence,
        "recurrence_days": task.recurrence_days,
        "recurrence_active": task.recurrence_active,
    }
    old_assignee_ids = {a.id for a in task.assignees}
    old_rev = _task_snapshot(task)

    for key, value in fields.items():
        setattr(task, key, value)

    if assignee_ids is not None:
        task.assignees = _resolve_assignees(db, assignee_ids)

    old_contractor_ids = {c.id for c in task.contractors}
    if contractor_ids is not None:
        task.contractors = _resolve_contractors(db, contractor_ids)

    # ---- завершение ----
    if task.status == TaskStatus.done and old["status"] != TaskStatus.done:
        task.completed_at = now_msk()
    if task.status != TaskStatus.done:
        task.completed_at = None
    if task.status == TaskStatus.cancelled and old["status"] != TaskStatus.cancelled:
        task.cancelled_at = now_msk()
    if task.status != TaskStatus.cancelled:
        task.cancelled_at = None

    # Если дедлайн сдвинули — сбросим метку уведомления, чтобы пересчитать
    if "deadline" in fields and task.deadline != old["deadline"]:
        task.last_notified_day = None

    # ---- повторение ----
    if task.recurrence == Recurrence.none or task.status == TaskStatus.cancelled:
        task.recurrence_active = False
        task.next_run_date = None
        if task.recurrence == Recurrence.none:
            task.series_id = None
    else:
        task.series_id = task.series_id or task.id
        rec_touched = any(k in fields for k in ("recurrence", "recurrence_days", "deadline"))
        if rec_active is False:
            task.recurrence_active = False
            task.next_run_date = None
        elif rec_active is True or rec_touched or task.next_run_date is None:
            task.recurrence_active = True
            task.next_run_date = first_next_run(task)

    db.commit()
    db.refresh(task)

    # ---- история изменений: кто, когда и что поменял ----
    new_rev = _task_snapshot(task)
    revisions = [
        TaskRevision(
            task_id=task.id,
            author_id=user.id,
            field=field,
            old_value=old_rev.get(field, ""),
            new_value=new_rev.get(field, ""),
        )
        for field in REVISION_FIELDS
        if old_rev.get(field, "") != new_rev.get(field, "")
    ]
    if revisions:
        db.add_all(revisions)
        db.commit()
        db.refresh(task)

    # ---- уведомления ----
    changes: list[str] = []
    if "title" in fields and task.title != old["title"]:
        changes.append("изменено название")
    if "description" in fields and task.description != old["description"]:
        changes.append("изменена суть задачи")
    if "stages" in fields and task.stages != old["stages"]:
        changes.append("изменена реализация задачи")
    if "initiator_comment" in fields:
        changes.append("изменён комментарий инициатора")
    if "tag" in fields and task.tag != old["tag"]:
        changes.append(
            f"периодичность: {TAG_LABELS_RU.get(old['tag'], old['tag'])} → {TAG_LABELS_RU.get(task.tag, task.tag)}"
        )
    if "status" in fields and task.status != old["status"]:
        changes.append(
            f"статус: {STATUS_LABELS_RU.get(old['status'], old['status'])} → "
            f"{STATUS_LABELS_RU.get(task.status, task.status)}"
        )
    if "deadline" in fields and task.deadline != old["deadline"]:
        old_dl = old["deadline"].isoformat() if old["deadline"] else "не указан"
        new_dl = task.deadline.isoformat() if task.deadline else "не указан"
        changes.append(f"дедлайн: {old_dl} → {new_dl}")
    if assignee_ids is not None:
        new_ids = {a.id for a in task.assignees}
        added = [a.full_name for a in task.assignees if a.id not in old_assignee_ids]
        removed_names = [u.full_name for u in db.scalars(
            select(User).where(User.id.in_(old_assignee_ids - new_ids))
        ).all()] if old_assignee_ids - new_ids else []
        if added:
            changes.append("добавлены исполнители: " + ", ".join(added))
        if removed_names:
            changes.append("убраны исполнители: " + ", ".join(removed_names))
    if contractor_ids is not None:
        new_cids = {c.id for c in task.contractors}
        added_c = [c.name for c in task.contractors if c.id not in old_contractor_ids]
        removed_c = [
            k.name
            for k in db.scalars(
                select(Contractor).where(Contractor.id.in_(old_contractor_ids - new_cids))
            ).all()
        ] if old_contractor_ids - new_cids else []
        if added_c:
            changes.append("добавлены контрагенты: " + ", ".join(added_c))
        if removed_c:
            changes.append("убраны контрагенты: " + ", ".join(removed_c))
    if any(k in fields for k in ("recurrence", "recurrence_days")) or rec_active is not None:
        if task.recurrence == Recurrence.none:
            changes.append("повтор задачи отключён")
        elif task.recurrence_active:
            period = RECURRENCE_LABELS_RU.get(task.recurrence, task.recurrence)
            if task.recurrence == Recurrence.interval:
                period = f"каждые {task.recurrence_days} дн."
            when = task.next_run_date.isoformat() if task.next_run_date else "—"
            changes.append(f"повтор задачи: {period}, следующая {when}")
        else:
            changes.append("повтор задачи остановлен")
    elif (
        task.status == TaskStatus.cancelled
        and old["status"] != TaskStatus.cancelled
        and old["recurrence_active"]
        and task.recurrence != Recurrence.none
    ):
        changes.append("повтор задачи остановлен")

    if task.status == TaskStatus.cancelled and old["status"] != TaskStatus.cancelled:
        _notify_change(
            db, task, user, changes,
            ntype=NotificationType.task_cancelled,
            email_subject="CRM: задача снята",
        )
    else:
        _notify_change(db, task, user, changes)

    # новые исполнители получают отдельное «вам назначена задача»
    if assignee_ids is not None:
        added_ids = [a.id for a in task.assignees if a.id not in old_assignee_ids]
        if added_ids:
            _notify_new_assignees(db, task, user.id, added_ids)

    return task_detail_dict(task, user)


@router.delete("/{task_id}", status_code=204)
def delete_task(task_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    if not can_delete(task, user):
        raise HTTPException(status_code=403, detail="Удалить задачу может только инициатор или руководство")
    # удалить файлы с диска
    for att in task.attachments:
        try:
            Path(att.path).unlink(missing_ok=True)
        except Exception:
            pass
    db.delete(task)
    db.commit()


# ---------- Рассылка по задаче ----------
@router.post("/{task_id}/send")
def send_mailing(
    task_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    from ..services.mailing import send_task

    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    if task.kind != TaskKind.mailing:
        raise HTTPException(status_code=400, detail="Это не задача-рассылка")
    if task.status == TaskStatus.cancelled:
        raise HTTPException(status_code=400, detail="Задача снята — рассылка недоступна")
    if not can_edit(task, user):
        raise HTTPException(status_code=403, detail="Недостаточно прав для отправки")

    result = send_task(db, task, actor_id=user.id)
    db.refresh(task)
    return {"result": result, "task": task_detail_dict(task, user)}


@router.post("/{task_id}/preview")
def preview_mailing(
    task_id: int,
    use_ai: bool = Query(False, description="дозаполнить недостающие поля через ИИ"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Предпросмотр письма для первого получателя (без отправки)."""
    from ..models import Contractor, MessageTemplate, ProjectObject
    from ..services.mailing import collect_recipients
    from ..services.templating import build_context, render

    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    template = db.get(MessageTemplate, task.mailing_template_id) if task.mailing_template_id else None
    if not template:
        raise HTTPException(status_code=400, detail="Не выбран шаблон письма")

    recipients = collect_recipients(task)
    if not recipients:
        raise HTTPException(status_code=400, detail="Нет получателей")

    contractor = None
    if recipients[0].get("contractor_id"):
        contractor = db.get(Contractor, recipients[0]["contractor_id"])
    if contractor is None and task.contractors:
        # ручной список получателей: данные письма берём из контрагента задачи
        contractor = task.contractors[0]
    project_obj = db.scalar(
        select(ProjectObject).where(ProjectObject.project_id == task.project_id)
    )
    try:
        extra = json.loads(task.mailing_vars or "{}")
    except json.JSONDecodeError:
        extra = {}

    ctx = build_context(task, contractor, project_obj, extra)
    subject, missing_s = render(template.subject or "", ctx)
    body, missing_b = render(template.body or "", ctx)
    missing = list(dict.fromkeys(missing_s + missing_b))

    ai_used = False
    if missing and use_ai:
        from ..services.ai_fill import fill_missing_values

        try:
            filled = fill_missing_values(db, task, contractor, missing)
        except Exception:  # noqa: BLE001
            filled = {}
        if filled:
            ai_used = True
            ctx.update(filled)
            subject, missing_s = render(template.subject or "", ctx)
            body, missing_b = render(template.body or "", ctx)
            missing = list(dict.fromkeys(missing_s + missing_b))

    return {
        "recipient": recipients[0].get("address") or recipients[0].get("name"),
        "channel": task.mailing_channel or template.channel.value,
        "subject": subject,
        "body": body,
        "missing": missing,
        "recipients_total": len(recipients),
        "ai_used": ai_used,
        "attachments": [d.filename for d in task.documents],
    }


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
            detail="Комментировать могут только ответственные, инициатор или руководство",
        )
    comment = Comment(task_id=task_id, author_id=user.id, text=data.text)
    db.add(comment)
    db.commit()
    db.refresh(comment)

    _notify_change(
        db, task, user,
        [f"добавлен комментарий: {(data.text[:120] + '…') if len(data.text) > 120 else data.text}"],
    )
    return comment


# ---------- Документы ----------
@router.post("/{task_id}/attachments", response_model=TaskDetail, status_code=201)
def upload_attachment(
    task_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Загрузить файл в задачу. Файл попадает в Хранилище и прикрепляется к задаче."""
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    if not can_edit(task, user):
        raise HTTPException(status_code=403, detail="Недостаточно прав для прикрепления файла")

    stored_name, original, size, mime = save_upload(file)
    folder = default_task_folder(db)
    doc = Document(
        folder_id=folder.id,
        filename=original,
        stored_name=stored_name,
        size=size,
        mime=mime,
        description=f"Задача №{task.id}",
        project_id=task.project_id,
        uploaded_by=user.id,
    )
    db.add(doc)
    db.flush()
    db.add(TaskDocument(task_id=task.id, document_id=doc.id))
    db.commit()
    db.refresh(task)

    _notify_change(db, task, user, [f"добавлен документ: {doc.filename}"])
    return task_detail_dict(task, user)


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
