"""Отправка email: режим log (в консоль) или smtp."""
from __future__ import annotations

import logging
import smtplib
from email.mime.text import MIMEText
from email.utils import formataddr

from ..config import settings

logger = logging.getLogger("crm.mailer")


def send_email(to_email: str, subject: str, body: str) -> bool:
    if not to_email:
        return False

    if settings.mail_mode != "smtp" or not settings.smtp_host:
        logger.info("[EMAIL:log] Кому: %s | Тема: %s\n%s", to_email, subject, body)
        return True

    try:
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = settings.smtp_from
        msg["To"] = to_email

        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            if settings.smtp_tls:
                server.starttls()
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.sendmail(settings.smtp_from, [to_email], msg.as_string())
        logger.info("[EMAIL:smtp] отправлено %s", to_email)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.error("[EMAIL:smtp] ошибка отправки %s: %s", to_email, exc)
        return False
