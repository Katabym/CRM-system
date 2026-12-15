"""Отправка email: режим log (в консоль) или smtp. Поддерживает вложения."""
from __future__ import annotations

import logging
import smtplib
import ssl
from email.header import Header
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import parseaddr
from pathlib import Path

from ..config import settings

logger = logging.getLogger("crm.mailer")


def _attachment_list(attachments) -> list[tuple[Path, str]]:
    """Привести вложения к [(путь, имя файла)] и пропустить несуществующие."""
    result: list[tuple[Path, str]] = []
    for item in attachments or []:
        try:
            path, filename = item
        except (TypeError, ValueError):
            continue
        p = Path(path)
        if p.exists():
            result.append((p, filename or p.name))
    return result


def _build_message(subject: str, body: str, attachments: list[tuple[Path, str]]) -> MIMEMultipart | MIMEText:
    if not attachments:
        msg = MIMEText(body, "plain", "utf-8")
    else:
        msg = MIMEMultipart()
        msg.attach(MIMEText(body, "plain", "utf-8"))
        for path, filename in attachments:
            try:
                data = path.read_bytes()
            except OSError as exc:
                logger.warning("Вложение %s не прочитано: %s", path, exc)
                continue
            part = MIMEApplication(data)
            part.add_header("Content-Disposition", "attachment", filename=("utf-8", "", filename))
            msg.attach(part)
    msg["Subject"] = Header(subject or "", "utf-8")
    return msg


def send_email(to_email: str, subject: str, body: str, attachments=None) -> bool:
    if not to_email:
        return False

    files = _attachment_list(attachments)

    if settings.mail_mode != "smtp" or not settings.smtp_host:
        names = ", ".join(name for _, name in files) or "нет"
        logger.info(
            "[EMAIL:log] Кому: %s | Тема: %s | Вложения: %s\n%s", to_email, subject, names, body
        )
        return True

    try:
        msg = _build_message(subject, body, files)
        msg["From"] = settings.smtp_from
        msg["To"] = to_email
        envelope_from = parseaddr(settings.smtp_from)[1] or settings.smtp_from

        if int(settings.smtp_ssl or 0):
            server: smtplib.SMTP = smtplib.SMTP_SSL(
                settings.smtp_host, settings.smtp_port,
                context=ssl.create_default_context(), timeout=15,
            )
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
        with server:
            if not int(settings.smtp_ssl or 0) and settings.smtp_tls:
                server.starttls()
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.sendmail(envelope_from, [to_email], msg.as_string())
        logger.info("[EMAIL:smtp] отправлено %s (вложений: %s)", to_email, len(files))
        return True
    except Exception as exc:  # noqa: BLE001
        logger.error("[EMAIL:smtp] ошибка отправки %s: %s", to_email, exc)
        return False
