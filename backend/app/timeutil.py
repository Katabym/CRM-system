"""Работа со временем в московском часовом поясе.

Хранение дат/времени в БД ведётся как наивное время МСК (без tzinfo),
чтобы при отображении не происходило сдвига UTC → локальное.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

MSK = timezone(timedelta(hours=3))


def now_msk() -> datetime:
    """Текущее время МСК как наивный datetime (для хранения в БД)."""
    return datetime.now(MSK).replace(tzinfo=None)


def today_msk():
    """Текущая дата по МСК."""
    return now_msk().date()
