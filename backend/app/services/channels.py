"""Каналы доставки уведомлений: email, Telegram, SMS.

Каждая функция возвращает строковый статус, а не bool, чтобы можно было
отличить реальную отправку от записи в лог:

* ``sent``    — провайдер принял сообщение;
* ``logged``  — сообщение только записано в лог (режим без отправки);
* ``error``   — ошибка отправки;
* ``skipped`` — канал не настроен или нет адреса.
"""
from __future__ import annotations

import logging

import httpx

from ..config import settings
from . import sms
from .mailer import send_email as _send_email_raw

logger = logging.getLogger("crm.channels")

STATUS_SENT = "sent"
STATUS_LOGGED = "logged"
STATUS_ERROR = "error"
STATUS_SKIPPED = "skipped"

# Ограничение Telegram на длину одного сообщения
TELEGRAM_MAX_LEN = 4096
TELEGRAM_CLIP = 4000


def clip_text(text: str, limit: int = TELEGRAM_CLIP) -> str:
    text = text or ""
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


# ---------------------------------------------------------------------------
# Email
# ---------------------------------------------------------------------------

def send_email(to_email: str | None, subject: str, body: str, attachments=None) -> str:
    if not to_email:
        return STATUS_SKIPPED
    ok = _send_email_raw(to_email, subject, body, attachments=attachments)
    if not ok:
        return STATUS_ERROR
    if settings.mail_mode == "smtp" and settings.smtp_host:
        return STATUS_SENT
    return STATUS_LOGGED


# ---------------------------------------------------------------------------
# Telegram
# ---------------------------------------------------------------------------

def _telegram_http(chat_id: str, text: str) -> bool:
    token = settings.telegram_bot_token
    kwargs: dict = {"timeout": httpx.Timeout(10.0, connect=5.0)}
    proxy = (settings.telegram_proxy or "").strip()
    if proxy:
        kwargs["proxy"] = proxy
    try:
        resp = httpx.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"},
            **kwargs,
        )
        if resp.status_code != 200:
            logger.error("[TG] %s: %s %s", chat_id, resp.status_code, resp.text[:300])
            return False
        return True
    except Exception as exc:  # noqa: BLE001
        logger.error("[TG] ошибка отправки %s: %s", chat_id, exc)
        return False


def send_telegram(chat_id: str | None, text: str) -> str:
    if not chat_id:
        return STATUS_SKIPPED
    if not settings.telegram_bot_token:
        return STATUS_SKIPPED
    # Внутри Telegram разметка HTML: экранируем то, что пришло из данных
    safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return STATUS_SENT if _telegram_http(str(chat_id), clip_text(safe)) else STATUS_ERROR


def send_telegram_html(chat_id: str | None, html_text: str) -> str:
    """Отправка уже подготовленного HTML (без экранирования)."""
    if not chat_id or not settings.telegram_bot_token:
        return STATUS_SKIPPED
    return STATUS_SENT if _telegram_http(str(chat_id), clip_text(html_text)) else STATUS_ERROR


# ---------------------------------------------------------------------------
# SMS (заготовка)
# ---------------------------------------------------------------------------

def send_sms(phone: str | None, text: str) -> str:
    number = sms.normalize_phone(phone)
    if not number:
        return STATUS_SKIPPED
    try:
        return sms.get_provider().send(number, clip_text(text, 480))
    except Exception as exc:  # noqa: BLE001
        logger.error("[SMS] ошибка отправки %s: %s", number, exc)
        return STATUS_ERROR


def is_sent(status: str) -> bool:
    """Считать ли доставку успешной (реальная отправка или лог-режим)."""
    return status in (STATUS_SENT, STATUS_LOGGED)
