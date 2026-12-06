"""Создание уведомлений и рассылка по каналам (панель, email, telegram)."""
from __future__ import annotations

import logging

import httpx
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Notification, NotificationType, User
from .mailer import send_email

logger = logging.getLogger("crm.notifier")


def send_telegram_message(chat_id: str, text: str) -> bool:
    token = settings.telegram_bot_token
    if not token or not chat_id:
        return False
    try:
        resp = httpx.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"},
            timeout=15,
        )
        return resp.status_code == 200
    except Exception as exc:  # noqa: BLE001
        logger.error("[TG] ошибка отправки %s: %s", chat_id, exc)
        return False


def notify_user(
    db: Session,
    user: User,
    ntype: NotificationType,
    message: str,
    task_id: int | None = None,
    email_subject: str = "CRM: уведомление",
) -> Notification | None:
    """Создаёт уведомление (с защитой от дублей) и рассылает по каналам."""
    notif = Notification(
        user_id=user.id,
        task_id=task_id,
        type=ntype,
        message=message,
    )
    db.add(notif)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return None  # такое уведомление уже есть

    # email (дублирование)
    if send_email(user.email, email_subject, message):
        notif.sent_email = True

    # telegram (если привязан)
    if user.telegram_chat_id and send_telegram_message(user.telegram_chat_id, message):
        notif.sent_telegram = True

    db.commit()
    db.refresh(notif)
    return notif
