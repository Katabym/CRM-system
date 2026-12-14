"""Фоновый планировщик: проверка дедлайнов и рассылка уведомлений.

Логика:
- за 2 дня до дедлайна и каждый день до него — уведомление "срок подходит к концу";
- после наступления дедлайна, если задача не завершена — уведомление о просрочке;
- при переносе дедлайна метка уведомления сбрасывается (см. tasks.update_task),
  поэтому уведомления пересчитываются заново.
Уведомления дублируются на email и в Telegram (через notifier).
"""
from __future__ import annotations

import logging
from datetime import timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import select

from .database import SessionLocal
from .models import CLOSED_TASK_STATUSES, NotificationType, Task, TaskStatus, User
from .services.notifier import notify_user
from .timeutil import today_msk

logger = logging.getLogger("crm.scheduler")
scheduler = BackgroundScheduler(timezone="Europe/Moscow")

# За сколько дней до дедлайна начинать напоминать
SOON_DAYS = 2


def check_deadlines() -> None:
    today = today_msk()
    horizon = today + timedelta(days=SOON_DAYS)
    db = SessionLocal()
    try:
        tasks = db.scalars(
            select(Task).where(
                Task.status.notin_(list(CLOSED_TASK_STATUSES)),
                Task.deadline.is_not(None),
                Task.deadline <= horizon,  # дедлайн в ближайшие 2 дня, сегодня или просрочен
            )
        ).unique().all()

        # 1) помечаем задачи и фиксируем изменения ДО рассылки,
        #    чтобы не держать блокировку БД во время сетевых вызовов
        pending: list[tuple[int, str, str, list[int], str]] = []
        for task in tasks:
            if task.last_notified_day == today:
                continue  # уже уведомляли сегодня

            days = (task.deadline - today).days
            recipient_ids = [a.id for a in task.assignees]
            if task.creator_id not in recipient_ids:
                recipient_ids.append(task.creator_id)

            if days < 0:
                ntype = NotificationType.overdue
                text = (
                    f"Просрочен дедлайн задачи «{task.title}» "
                    f"(срок был {task.deadline.isoformat()}, просрочка {-days} дн.)."
                )
                subject = "CRM: просрочен дедлайн"
            else:
                ntype = NotificationType.deadline_soon
                if days == 0:
                    when = "сегодня"
                elif days == 1:
                    when = "завтра"
                else:
                    when = f"через {days} дн."
                text = f"Приближается дедлайн задачи «{task.title}» — {when} ({task.deadline.isoformat()})."
                subject = "CRM: приближается дедлайн"

            pending.append((task.id, ntype, text, recipient_ids, subject))
            task.last_notified_day = today

        db.commit()

        # 2) рассылка
        for task_id, ntype, text, recipient_ids, subject in pending:
            users = db.scalars(select(User).where(User.id.in_(recipient_ids))).all()
            for u in users:
                notify_user(db, u, ntype, text, task_id, email_subject=subject)

    except Exception as exc:  # noqa: BLE001
        logger.error("Ошибка проверки дедлайнов: %s", exc)
        db.rollback()
    finally:
        db.close()


def create_recurring_copies() -> None:
    """Создать копии регулярных задач, у которых наступил срок."""
    from .services.recurrence import create_due_copies

    db = SessionLocal()
    try:
        create_due_copies(db)
    except Exception as exc:  # noqa: BLE001
        logger.error("Ошибка создания копий регулярных задач: %s", exc)
        db.rollback()
    finally:
        db.close()


def send_due_mailings() -> None:
    """Отправить задачи-рассылки, у которых наступил срок."""
    from .services.mailing import send_due_mailings as run_mailings

    db = SessionLocal()
    try:
        count = run_mailings(db)
        if count:
            logger.info("Отправлено рассылок: %s", count)
    except Exception as exc:  # noqa: BLE001
        logger.error("Ошибка отправки рассылок: %s", exc)
        db.rollback()
    finally:
        db.close()


def run_agent_jobs() -> None:
    """Задания агента: запускаем те, у которых наступила дата (проверка раз в сутки)."""
    from .services.agent_jobs import run_due_jobs

    db = SessionLocal()
    try:
        count = run_due_jobs(db)
        if count:
            logger.info("Выполнено заданий агента: %s", count)
    except Exception as exc:  # noqa: BLE001
        logger.error("Ошибка выполнения заданий агента: %s", exc)
        db.rollback()
    finally:
        db.close()


def start_scheduler() -> None:
    if scheduler.running:
        return
    # раз в день в 09:00; при желании можно добавить интервал
    scheduler.add_job(check_deadlines, "cron", hour=9, minute=0, id="deadline_check")
    # однократный прогон при старте
    scheduler.add_job(check_deadlines, "date", id="deadline_check_startup")
    # регулярные задачи: раз в день в 00:05 и один раз при старте
    scheduler.add_job(create_recurring_copies, "cron", hour=0, minute=5, id="recurring_copies")
    scheduler.add_job(create_recurring_copies, "date", id="recurring_copies_startup")
    # рассылки: каждый день в 09:00 (после проверки дедлайнов)
    scheduler.add_job(send_due_mailings, "cron", hour=9, minute=10, id="due_mailings")
    # задания агента: раз в сутки в 09:15 и один раз при старте (догоняем пропущенные)
    scheduler.add_job(run_agent_jobs, "cron", hour=9, minute=15, id="agent_jobs")
    scheduler.add_job(run_agent_jobs, "date", id="agent_jobs_startup")
    scheduler.start()
    logger.info("Планировщик задач запущен")


def shutdown_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
