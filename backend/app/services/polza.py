"""Polza.ai: баланс организации, расход API-ключа и история генераций.

Эндпоинты (см. документацию Polza.ai):
* GET {api}/v2/balance       — amount, available, reservedAmount, spentAmount, updatedAt
* GET {base}/key             — usage_daily / usage_weekly / usage_monthly, лимит ключа
* GET {base}/history/generations — список генераций с cost (₽) и usage (токены)

``base`` — это LLM_BASE_URL (…/api/v1), ``api`` — тот же адрес без /v1.
Ответы кешируются на CACHE_TTL секунд.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, time as dt_time, timedelta

import httpx

from ..config import settings
from ..timeutil import today_msk

logger = logging.getLogger("crm.polza")

CACHE_TTL = 60
_CACHE: dict = {"ts": 0.0, "data": None}


class PolzaError(RuntimeError):
    pass


def _base() -> str:
    return (settings.llm_base_url or "").strip().rstrip("/")


def _api_root() -> str:
    base = _base()
    if base.endswith("/v1"):
        return base[:-3]
    return base


def _headers() -> dict:
    return {
        "Authorization": f"Bearer {(settings.llm_api_key or '').strip()}",
        "Accept-Language": "ru",
    }


def _get(url: str, params: dict | None = None) -> dict:
    kwargs: dict = {"timeout": httpx.Timeout(float(settings.llm_timeout), connect=10.0)}
    proxy = (settings.llm_proxy or "").strip()
    if proxy:
        kwargs["proxy"] = proxy
    try:
        resp = httpx.get(url, params=params, headers=_headers(), **kwargs)
    except Exception as exc:  # noqa: BLE001
        raise PolzaError(f"Нет связи с Polza.ai: {exc}") from exc
    if resp.status_code != 200:
        detail = ""
        try:
            err = resp.json().get("error") or {}
            detail = str(err.get("message") or "")
        except Exception:  # noqa: BLE001
            detail = (resp.text or "")[:200]
        raise PolzaError(
            f"Polza.ai вернула ошибку {resp.status_code}" + (f": {detail}" if detail else "")
        )
    try:
        data = resp.json()
    except ValueError as exc:
        raise PolzaError("Неожиданный ответ Polza.ai") from exc
    return data if isinstance(data, dict) else {}


def _num(value) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def get_balance() -> dict:
    raw = _get(f"{_api_root()}/v2/balance")
    return {
        "amount": _num(raw.get("amount")),
        "available": _num(raw.get("available")),
        "reserved": _num(raw.get("reservedAmount")),
        "spent_total": _num(raw.get("spentAmount")),
        "updated_at": raw.get("updatedAt"),
    }


def get_key_info() -> dict:
    raw = _get(f"{_base()}/key")
    return {
        "label": raw.get("label") or "",
        "usage": _num(raw.get("usage")),
        "usage_daily": _num(raw.get("usage_daily")),
        "usage_weekly": _num(raw.get("usage_weekly")),
        "usage_monthly": _num(raw.get("usage_monthly")),
        "limit": _num(raw.get("limit")),
        "limit_remaining": _num(raw.get("limit_remaining")),
        "limit_reset": raw.get("limit_reset"),
    }


def get_generations_today(limit: int = 20) -> list[dict]:
    # период дня по МСК: сегодня 00:00 МСК = вчера 21:00 UTC
    start_utc = datetime.combine(today_msk(), dt_time.min) - timedelta(hours=3)
    params = {
        "dateFrom": start_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "limit": max(1, min(int(limit), 100)),
        "sortBy": "createdAt",
        "sortOrder": "desc",
    }
    raw = _get(f"{_base()}/history/generations", params=params)
    items = raw.get("items") or []
    result: list[dict] = []
    for item in items[:limit]:
        if not isinstance(item, dict):
            continue
        usage = item.get("usage") if isinstance(item.get("usage"), dict) else {}
        result.append(
            {
                "id": item.get("id"),
                "model": item.get("model") or item.get("modelDisplayName") or "",
                "cost": _num(item.get("cost")),
                "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
                "total_tokens": usage.get("total_tokens"),
                "status": item.get("status") or "",
                "created_at": item.get("createdAt"),
            }
        )
    return result


def summary(force: bool = False) -> dict:
    """Баланс + расходы ключа + генерации за сегодня (с кешем)."""
    now = time.time()
    if not force and _CACHE["data"] is not None and now - _CACHE["ts"] < CACHE_TTL:
        data = dict(_CACHE["data"])
        data["cached"] = True
        data["cache_age"] = int(now - _CACHE["ts"])
        return data

    if not _base() or not (settings.llm_api_key or "").strip():
        return {
            "balance": None,
            "key": None,
            "generations": [],
            "errors": ["ИИ не настроен: заполните LLM_BASE_URL и LLM_API_KEY в backend/.env"],
            "fetched_at": datetime.now().isoformat(timespec="seconds"),
            "cached": False,
        }

    errors: list[str] = []
    balance = None
    key = None
    generations: list[dict] = []

    try:
        balance = get_balance()
    except PolzaError as exc:
        errors.append(f"Баланс: {exc}")
        logger.warning("Polza баланс: %s", exc)
    try:
        key = get_key_info()
    except PolzaError as exc:
        errors.append(f"Расходы ключа: {exc}")
        logger.warning("Polza расходы: %s", exc)
    try:
        generations = get_generations_today()
    except PolzaError as exc:
        errors.append(f"История генераций: {exc}")
        logger.warning("Polza история: %s", exc)

    data = {
        "balance": balance,
        "key": key,
        "generations": generations,
        "errors": errors,
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "cached": False,
    }
    if not errors:
        _CACHE["ts"] = now
        _CACHE["data"] = data
    return data
