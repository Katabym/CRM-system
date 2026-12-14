"""Вспомогательные функции для сериализации и прав доступа по задачам."""
from __future__ import annotations

import json
from datetime import date, datetime

from ..deps import is_management
from ..models import Task, User
from ..timeutil import today_msk


def days_left(deadline: date | None) -> int | None:
    if deadline is None:
        return None
    return (deadline - today_msk()).days


def is_assignee_or_creator(task: Task, user: User) -> bool:
    if task.creator_id == user.id:
        return True
    return any(a.id == user.id for a in task.assignees)


def can_comment(task: Task, user: User) -> bool:
    # Руководство — всегда; остальные — только ответственные/создатель
    if is_management(user):
        return True
    return is_assignee_or_creator(task, user)


def can_edit(task: Task, user: User) -> bool:
    # Изменять задачу (в т.ч. статус/тег/ответственных/реализацию/вложения):
    # руководство — любые, остальные — только создатель или ответственный.
    if is_management(user):
        return True
    return is_assignee_or_creator(task, user)


def can_delete(task: Task, user: User) -> bool:
    # Руководство — любые; остальные — только свои созданные
    if is_management(user):
        return True
    return task.creator_id == user.id


def _json_dict(raw: str | None) -> dict:
    try:
        value = json.loads(raw or "{}")
        return value if isinstance(value, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def task_detail_dict(task: Task, user: User | None = None) -> dict:
    data = {
        "id": task.id,
        "project_id": task.project_id,
        "project": task.project,
        "title": task.title,
        "tag": task.tag,
        "status": task.status,
        "deadline": task.deadline,
        "created_at": task.created_at,
        "creator": task.creator,
        "assignees": task.assignees,
        "description": task.description,
        "stages": task.stages,
        "initiator_comment": task.initiator_comment,
        "completed_at": task.completed_at,
        "cancelled_at": task.cancelled_at,
        "comments": sorted(task.comments, key=lambda c: c.created_at),
        "revisions": sorted(
            task.revisions, key=lambda r: (r.created_at, r.id), reverse=True
        ),
        "attachments": task.attachments,
        "documents": task.documents,
        "contractors": task.contractors,
        "days_left": days_left(task.deadline),
        "recurrence": task.recurrence,
        "recurrence_days": task.recurrence_days,
        "series_id": task.series_id,
        "next_run_date": task.next_run_date,
        "recurrence_active": task.recurrence_active,
        "kind": task.kind,
        "mailing_template_id": task.mailing_template_id,
        "mailing_template_name": task.mailing_template.name if task.mailing_template else None,
        "mailing_channel": task.mailing_channel or "",
        "mailing_source": task.mailing_source or "contractors",
        "mailing_recipients": task.mailing_recipients or "",
        "mailing_vars": _json_dict(task.mailing_vars),
    }
    if user is not None:
        data["can_edit"] = can_edit(task, user)
        data["can_comment"] = can_comment(task, user)
        data["can_delete"] = can_delete(task, user)
    return data
