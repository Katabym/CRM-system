"""Создание уведомлений и рассылка по каналам (панель, email, Telegram, SMS)."""
from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import datetime, time

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Notification, NotificationType, User
from ..timeutil import today_msk
from . import channels

logger = logging.getLogger("crm.notifier")

# Для этих типов одно и то же сообщение за день не повторяется.
DEDUP_TYPES = frozenset({NotificationType.deadline_soon, NotificationType.overdue})


def send_telegram_message(chat_id: str, text: str) -> bool:
    """Совместимость со старым кодом."""
    return channels.send_telegram(chat_id, text) == channels.STATUS_SENT


def _already_sent_today(
    db: Session, user_id: int, ntype: NotificationType, message: str, task_id: int | None
) -> bool:
    day_start = datetime.combine(today_msk(), time.min)
    stmt = select(Notification.id).where(
        Notification.user_id == user_id,
        Notification.type == ntype,
        Notification.message == message,
        Notification.created_at >= day_start,
    )
    if task_id is None:
        stmt = stmt.where(Notification.task_id.is_(None))
    else:
        stmt = stmt.where(Notification.task_id == task_id)
    return db.scalar(stmt.limit(1)) is not None


def notify_user(
    db: Session,
    user: User,
    ntype: NotificationType,
    message: str,
    task_id: int | None = None,
    email_subject: str = "CRM: уведомление",
) -> Notification | None:
    """Создаёт уведомление и рассылает по каналам.

    Запись в БД фиксируется ДО сетевых вызовов: иначе транзакция держит
    блокировку SQLite всё время отправки (до десятков секунд), и API
    получает «database is locked».
    """
    if ntype in DEDUP_TYPES and _already_sent_today(db, user.id, ntype, message, task_id):
        return None  # такое уведомление сегодня уже было

    notif = Notification(
        user_id=user.id,
        task_id=task_id,
        type=ntype,
        message=message,
    )
    db.add(notif)
    db.commit()
    db.refresh(notif)

    delivered = False
    if channels.send_email(user.email, email_subject, message) == channels.STATUS_SENT:
        notif.sent_email = True
        delivered = True

    if user.telegram_chat_id:
        if channels.send_telegram(user.telegram_chat_id, message) == channels.STATUS_SENT:
            notif.sent_telegram = True
            delivered = True

    if settings.sms_notify_employees and user.phone:
        if channels.send_sms(user.phone, message) == channels.STATUS_SENT:
            notif.sent_sms = True
            delivered = True

    if delivered:
        db.commit()
        db.refresh(notif)
    return notif


def notify_users(
    db: Session,
    users: Iterable[User],
    ntype: NotificationType,
    message: str,
    task_id: int | None = None,
    email_subject: str = "CRM: уведомление",
    exclude_user_ids: Iterable[int] = (),
) -> int:
    """Уведомить несколько пользователей без дублей. Возвращает число созданных."""
    skip = set(exclude_user_ids)
    seen: set[int] = set()
    created = 0
    for user in users:
        if user is None or user.id in skip or user.id in seen:
            continue
        seen.add(user.id)
        if notify_user(db, user, ntype, message, task_id, email_subject):
            created += 1
    return created
