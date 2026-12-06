"""Вспомогательные функции для сериализации и прав доступа по задачам."""
from __future__ import annotations

from datetime import date, datetime

from ..deps import is_boss_or_admin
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
    # Начальник/админ — всегда; остальные — только ответственные/создатель
    if is_boss_or_admin(user):
        return True
    return is_assignee_or_creator(task, user)


def can_edit(task: Task, user: User) -> bool:
    # Изменять статус/тег/ответственных/вложения: начальник/админ — любые,
    # остальные — только создатель или ответственный за задачу.
    if is_boss_or_admin(user):
        return True
    return is_assignee_or_creator(task, user)


def can_delete(task: Task, user: User) -> bool:
    # Начальник/админ — любые; остальные — только свои созданные
    if is_boss_or_admin(user):
        return True
    return task.creator_id == user.id


def task_detail_dict(task: Task) -> dict:
    return {
        "id": task.id,
        "project_id": task.project_id,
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
        "comments": sorted(task.comments, key=lambda c: c.created_at),
        "attachments": task.attachments,
        "days_left": days_left(task.deadline),
    }
