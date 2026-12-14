"""Отправка задач-рассылок.

Порядок:
1. собрать получателей (контрагенты задачи или ручной список);
2. для каждого собрать значения переменных: контрагент → карточка объекта →
   значения из задачи → ИИ (если он настроен и чего-то не хватает);
3. если всё заполнено — отправить и записать в журнал;
4. если все отправки успешны — задача завершается сама;
5. иначе задача остаётся открытой, создатель и исполнители получают уведомление.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    CLOSED_TASK_STATUSES,
    Comment,
    Contractor,
    Message,
    MessageStatus,
    MessageTemplate,
    NotificationType,
    ProjectObject,
    Task,
    TaskStatus,
    TemplateChannel,
)
from ..timeutil import now_msk, today_msk
from . import channels
from .notifier import notify_users
from .storage_files import resolve_stored
from .templating import build_context, render

logger = logging.getLogger("crm.mailing")

OK_STATUSES = {MessageStatus.sent, MessageStatus.logged}


def _parse_manual(raw: str) -> list[str]:
    items: list[str] = []
    for chunk in (raw or "").replace(";", "\n").replace(",", "\n").splitlines():
        value = chunk.strip()
        if value and value not in items:
            items.append(value)
    return items


def _address_for(contractor: Contractor, channel: str) -> str:
    if channel == TemplateChannel.telegram.value or channel == "telegram":
        return contractor.telegram_chat_id or ""
    if channel == "sms":
        return contractor.phone or ""
    return contractor.email or ""


def collect_recipients(task: Task) -> list[dict]:
    """[{channel, address, contractor_id, name}]"""
    channel = (task.mailing_channel or "").strip() or "email"
    recipients: list[dict] = []
    if (task.mailing_source or "contractors") == "manual":
        for addr in _parse_manual(task.mailing_recipients):
            recipients.append(
                {"channel": channel, "address": addr, "contractor_id": None, "name": addr}
            )
        return recipients

    for c in task.contractors:
        recipients.append(
            {
                "channel": channel,
                "address": _address_for(c, channel),
                "contractor_id": c.id,
                "name": c.name,
            }
        )
    return recipients


def _already_done(db: Session, task_id: int, channel: str) -> set[str]:
    rows = db.scalars(
        select(Message).where(
            Message.task_id == task_id,
            Message.channel == channel,
            Message.status.in_([MessageStatus.sent, MessageStatus.logged]),
        )
    ).all()
    return {r.recipient for r in rows}


def _ai_fill(db: Session, task: Task, contractor, missing: list[str]) -> dict[str, str]:
    """Дозаполнение недостающих переменных из документов контрагента."""
    try:
        from .ai_fill import fill_missing_values
    except Exception:  # noqa: BLE001
        return {}
    try:
        return fill_missing_values(db, task, contractor, missing) or {}
    except Exception as exc:  # noqa: BLE001
        logger.warning("ИИ не смог заполнить поля: %s", exc)
        return {}


def task_attachments(task: Task) -> list[tuple]:
    """Файлы документов, прикреплённых к задаче (для вложений в письмо)."""
    result: list[tuple] = []
    for doc in task.documents:
        path = resolve_stored(doc)
        if path:
            result.append((path, doc.filename))
    return result


def send_task(db: Session, task: Task, actor_id: int | None = None) -> dict:
    """Разослать письма по задаче. Возвращает сводку."""
    template = db.get(MessageTemplate, task.mailing_template_id) if task.mailing_template_id else None
    if not template:
        return {"ok": False, "error": "Не выбран шаблон письма", "sent": 0, "failed": 0}

    channel = (task.mailing_channel or template.channel.value or "email").strip()
    project_obj = db.scalar(
        select(ProjectObject).where(ProjectObject.project_id == task.project_id)
    )
    try:
        extra = json.loads(task.mailing_vars or "{}")
    except json.JSONDecodeError:
        extra = {}

    recipients = collect_recipients(task)
    if not recipients:
        return {"ok": False, "error": "Нет получателей", "sent": 0, "failed": 0}

    done = _already_done(db, task.id, channel)
    attachments = task_attachments(task) if channel == "email" else []

    sent = 0
    failed = 0
    problems: list[str] = []

    for rcpt in recipients:
        address = (rcpt.get("address") or "").strip()
        if not address:
            failed += 1
            problems.append(f"{rcpt['name']}: не указан адрес для канала {channel}")
            db.add(
                Message(
                    task_id=task.id,
                    template_id=template.id,
                    channel=channel,
                    recipient=rcpt["name"],
                    contractor_id=rcpt.get("contractor_id"),
                    subject=template.subject or "",
                    body="",
                    status=MessageStatus.missing_data,
                    error=f"не указан адрес для канала {channel}",
                    sent_by=actor_id,
                )
            )
            db.commit()
            continue

        if address in done:
            continue  # уже отправляли этому получателю

        contractor = db.get(Contractor, rcpt["contractor_id"]) if rcpt.get("contractor_id") else None
        if contractor is None and task.contractors:
            # ручной список: данные письма берём из первого контрагента задачи
            contractor = task.contractors[0]
        ctx = build_context(task, contractor, project_obj, extra)

        subject, missing_subject = render(template.subject or "", ctx)
        body, missing_body = render(template.body or "", ctx)
        missing = list(dict.fromkeys(missing_subject + missing_body))

        if missing:
            filled = _ai_fill(db, task, contractor, missing)
            if filled:
                for key, value in filled.items():
                    if value and str(value).strip():
                        ctx[key] = str(value).strip()
                subject, missing_subject = render(template.subject or "", ctx)
                body, missing_body = render(template.body or "", ctx)
                missing = list(dict.fromkeys(missing_subject + missing_body))

        if missing:
            failed += 1
            text = "не заполнено: " + ", ".join(missing)
            problems.append(f"{rcpt['name']}: {text}")
            db.add(
                Message(
                    task_id=task.id,
                    template_id=template.id,
                    channel=channel,
                    recipient=address,
                    contractor_id=rcpt.get("contractor_id"),
                    subject=subject,
                    body=body,
                    status=MessageStatus.missing_data,
                    error=text,
                    sent_by=actor_id,
                )
            )
            db.commit()
            continue

        if channel == "telegram":
            result = channels.send_telegram(address, body)
        elif channel == "sms":
            result = channels.send_sms(address, body)
        else:
            result = channels.send_email(address, subject or "CRM", body, attachments=attachments)

        if channels.is_sent(result):
            status = MessageStatus.sent if result == channels.STATUS_SENT else MessageStatus.logged
            sent += 1
        else:
            status = MessageStatus.error
            failed += 1
            problems.append(f"{rcpt['name']}: ошибка отправки ({result})")

        db.add(
            Message(
                task_id=task.id,
                template_id=template.id,
                channel=channel,
                recipient=address,
                contractor_id=rcpt.get("contractor_id"),
                subject=subject,
                body=body,
                status=status,
                error="" if status != MessageStatus.error else f"ошибка отправки: {result}",
                sent_by=actor_id,
            )
        )
        db.commit()

    # остались ли проблемные попытки в журнале по этой задаче
    pending_errors = db.scalars(
        select(Message).where(
            Message.task_id == task.id,
            Message.status.in_([MessageStatus.error, MessageStatus.missing_data]),
        )
    ).all()

    if not pending_errors and sent:
        task.status = TaskStatus.done
        task.completed_at = now_msk()
        db.add(
            Comment(
                task_id=task.id,
                author_id=actor_id or task.creator_id,
                text=f"Рассылка выполнена: отправлено {sent}.",
            )
        )
        db.commit()
        logger.info("Задача %s: рассылка завершена, отправлено %s", task.id, sent)
    elif problems:
        text = (
            f"Рассылка по задаче «{task.title}» не завершена.\n"
            + "\n".join(problems[:10])
        )
        recipients_users = list(task.assignees)
        if task.creator:
            recipients_users.append(task.creator)
        notify_users(
            db,
            recipients_users,
            NotificationType.mailing_result,
            text,
            task.id,
            email_subject="CRM: рассылка не выполнена",
            exclude_user_ids=[actor_id] if actor_id else [],
        )

    return {
        "ok": not pending_errors,
        "sent": sent,
        "failed": failed,
        "problems": problems,
        "task_status": task.status.value,
    }


def send_due_mailings(db: Session) -> int:
    """Отправить рассылки, у которых наступил дедлайн (вызывается планировщиком)."""
    today = today_msk()
    tasks = db.scalars(
        select(Task).where(
            Task.kind == "mailing",
            Task.status.notin_(list(CLOSED_TASK_STATUSES)),
            Task.mailing_template_id.is_not(None),
            Task.deadline.is_not(None),
            Task.deadline <= today,
        )
    ).unique().all()

    count = 0
    for task in tasks:
        try:
            result = send_task(db, task, actor_id=None)
            if result.get("sent"):
                count += 1
        except Exception as exc:  # noqa: BLE001
            logger.error("Ошибка рассылки по задаче %s: %s", task.id, exc)
            db.rollback()
    return count
