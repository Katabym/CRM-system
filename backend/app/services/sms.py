"""Заготовка SMS-канала.

Реальная отправка пока не подключена: по умолчанию провайдер ``log`` только
пишет сообщение в лог. Чтобы включить SMS, достаточно реализовать провайдера
в этом файле и указать SMS_PROVIDER в .env.
"""
from __future__ import annotations

import logging
import re

import httpx

from ..config import settings

logger = logging.getLogger("crm.sms")

STATUS_SENT = "sent"
STATUS_LOGGED = "logged"
STATUS_ERROR = "error"
STATUS_SKIPPED = "skipped"


def normalize_phone(phone: str | None) -> str:
    """Привести номер к виду +7XXXXXXXXXX, насколько это возможно."""
    if not phone:
        return ""
    digits = re.sub(r"\D", "", phone)
    if not digits:
        return ""
    if len(digits) == 11 and digits[0] in ("7", "8"):
        return "+7" + digits[1:]
    if len(digits) == 10:
        return "+7" + digits
    return "+" + digits


class SmsProvider:
    """Базовый интерфейс провайдера."""

    name = "base"

    def send(self, phone: str, text: str) -> str:  # pragma: no cover - интерфейс
        raise NotImplementedError


class LogSmsProvider(SmsProvider):
    """Пишет сообщение в лог. Используется по умолчанию и в разработке."""

    name = "log"

    def send(self, phone: str, text: str) -> str:
        logger.info("[SMS:log] Кому: %s | %s", phone, text)
        return STATUS_LOGGED


class ApiSmsProvider(SmsProvider):
    """Каркас для реального провайдера (SMS.ru / SMSC и т.п.).

    Здесь нужно добавить HTTP-запрос к API провайдера, используя
    settings.sms_api_key и settings.sms_sender. Пока честно сообщает,
    что отправка не настроена.
    """

    name = "api"

    def send(self, phone: str, text: str) -> str:
        if not settings.sms_api_key:
            logger.warning("[SMS:api] не задан SMS_API_KEY, отправка невозможна")
            return STATUS_ERROR
        logger.error(
            "[SMS:api] провайдер %s ещё не реализован (номер %s)",
            settings.sms_provider,
            phone,
        )
        return STATUS_ERROR


def get_provider() -> SmsProvider:
    mode = (settings.sms_provider or "log").strip().lower()
    if mode in ("", "log", "none", "off"):
        return LogSmsProvider()
    return ApiSmsProvider()
