"""Регулярные задачи: расчёт следующей даты и создание копий по календарю.

Логика серии:
* у задачи, которая сейчас «держит» серию, заполнено ``next_run_date`` и
  ``recurrence_active = True``;
* когда наступает ``next_run_date``, создаётся копия; прежняя задача
  помечается ``recurrence_active = False`` (история), копия становится
  активной и получает своё ``next_run_date``;
* копии создаются строго по календарю, даже если предыдущая не завершена;
* длительность «постановка → дедлайн» сохраняется у копий.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta

from dateutil.relativedelta import relativedelta
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import NotificationType, Recurrence, Task, TaskStatus
from ..timeutil import today_msk
from .notifier import notify_users

logger = logging.getLogger("crm.recurrence")

# Сколько копий максимум создавать за один проход (защита от лавины,
# если сервер был выключен несколько периодов).
MAX_CATCHUP = 12


def add_period(base: date, recurrence: Recurrence, days: int | None) -> date | None:
    """Прибавить один период к дате."""
    if recurrence == Recurrence.weekly:
        return base + timedelta(days=7)
    if recurrence == Recurrence.monthly:
        return base + relativedelta(months=1)
    if recurrence == Recurrence.interval:
        step = days or 0
        if step <= 0:
            return None
        return base + timedelta(days=step)
    return None


def task_duration_days(task: Task) -> int | None:
    """Сколько дней между постановкой и дедлайном (для копий)."""
    if not task.deadline or not task.created_at:
        return None
    return (task.deadline - task.created_at.date()).days


def first_next_run(task: Task) -> date | None:
    """Дата первого запуска серии.

    Считается от дедлайна (или даты постановки), но не раньше сегодняшнего
    дня — иначе включение повторения у старой задачи создало бы сразу
    много копий.
    """
    if task.recurrence == Recurrence.none:
        return None
    base = task.deadline or (task.created_at.date() if task.created_at else today_msk())
    nxt = add_period(base, task.recurrence, task.recurrence_days)
    if nxt is None:
        return None
    today = today_msk()
    return max(nxt, today)


def _copy_task(db: Session, source: Task, run_date: date) -> Task:
    """Создать копию задачи на дату run_date."""
    duration = task_duration_days(source)
    deadline = (run_date + timedelta(days=duration)) if duration is not None else None

    copy = Task(
        project_id=source.project_id,
        creator_id=source.creator_id,
        title=source.title,
        description=source.description,
        stages=source.stages,
        tag=source.tag,
        status=TaskStatus.assigned,
        deadline=deadline,
        initiator_comment=source.initiator_comment,
        created_at=datetime.combine(run_date, time(9, 0)),
        recurrence=source.recurrence,
        recurrence_days=source.recurrence_days,
        series_id=source.series_id or source.id,
        recurrence_active=True,
        next_run_date=add_period(run_date, source.recurrence, source.recurrence_days),
        kind=source.kind,
        mailing_template_id=source.mailing_template_id,
        mailing_channel=source.mailing_channel,
        mailing_source=source.mailing_source,
        mailing_recipients=source.mailing_recipients,
        mailing_vars=source.mailing_vars,
    )
    copy.assignees = list(source.assignees)
    copy.contractors = list(source.contractors)
    copy.documents = list(source.documents)
    db.add(copy)
    db.flush()

    # дальше серию ведёт копия, исходная задача остаётся в истории
    source.recurrence_active = False

    return copy


def create_due_copies(db: Session) -> int:
    """Создать все копии, срок которых наступил. Возвращает число копий."""
    today = today_msk()
    due = db.scalars(
        select(Task).where(
            Task.recurrence != Recurrence.none,
            Task.recurrence_active.is_(True),
            Task.status != TaskStatus.cancelled,
            Task.next_run_date.is_not(None),
            Task.next_run_date <= today,
        )
    ).unique().all()

    created_total = 0
    new_tasks: list[Task] = []
    for task in due:
        current = task
        created_here = 0
        while (
            created_here < MAX_CATCHUP
            and current.next_run_date is not None
            and current.next_run_date <= today
        ):
            run_date = current.next_run_date
            new_task = _copy_task(db, current, run_date)
            current = new_task
            created_here += 1
            new_tasks.append(new_task)
        created_total += created_here

    # фиксируем копии до рассылки, чтобы не держать блокировку БД при отправке
    db.commit()

    for new_task in new_tasks:
        text = (
            f"Создана новая задача по повторению: «{new_task.title}». "
            f"Проект: {new_task.project.name if new_task.project else '—'}. "
            f"Дедлайн: {new_task.deadline.isoformat() if new_task.deadline else 'не указан'}."
        )
        notify_users(
            db,
            list(new_task.assignees),
            NotificationType.task_assigned,
            text,
            new_task.id,
            email_subject="CRM: новая задача по повторению",
            exclude_user_ids=[new_task.creator_id],
        )

    if created_total:
        logger.info("Создано копий регулярных задач: %s", created_total)
    return created_total
