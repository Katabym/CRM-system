"""Клиент ИИ: любой OpenAI-совместимый API (POST /chat/completions).

Ключ хранится только на сервере, в браузер не попадает.
Если ключ/URL/модель не заданы — функции ИИ сообщают «ИИ не настроен».
"""
from __future__ import annotations

import logging

import httpx

from ..config import settings

logger = logging.getLogger("crm.llm")


class LLMNotConfigured(RuntimeError):
    pass


class LLMError(RuntimeError):
    pass


def is_configured() -> bool:
    return bool(
        (settings.llm_base_url or "").strip()
        and (settings.llm_api_key or "").strip()
        and (settings.llm_model or "").strip()
    )


def status() -> dict:
    return {
        "configured": is_configured(),
        "model": settings.llm_model if is_configured() else "",
        "base_url": settings.llm_base_url if is_configured() else "",
    }


def chat(messages: list[dict], temperature: float = 0.2, max_tokens: int = 1500) -> str:
    """Запрос к модели. Возвращает текст ответа."""
    if not is_configured():
        raise LLMNotConfigured("ИИ не настроен")

    base = settings.llm_base_url.rstrip("/")
    url = f"{base}/chat/completions"
    payload = {
        "model": settings.llm_model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    headers = {
        "Authorization": f"Bearer {settings.llm_api_key}",
        "Content-Type": "application/json",
    }
    kwargs: dict = {"timeout": httpx.Timeout(float(settings.llm_timeout), connect=10.0)}
    proxy = (settings.llm_proxy or "").strip()
    if proxy:
        kwargs["proxy"] = proxy

    try:
        resp = httpx.post(url, json=payload, headers=headers, **kwargs)
    except Exception as exc:  # noqa: BLE001
        logger.error("Ошибка запроса к модели: %s", exc)
        raise LLMError(f"Нет связи с моделью: {exc}") from exc

    if resp.status_code != 200:
        logger.error("Модель вернула %s: %s", resp.status_code, resp.text[:500])
        detail = ""
        try:
            err = resp.json().get("error") or {}
            detail = str(err.get("message") or "")
        except Exception:  # noqa: BLE001
            detail = (resp.text or "")[:200]
        raise LLMError(
            f"Модель вернула ошибку {resp.status_code}" + (f": {detail}" if detail else "")
        )

    try:
        data = resp.json()
        choice = data["choices"][0]
        message = choice.get("message") or {}
        content = message.get("content")
        if isinstance(content, list):  # некоторые провайдеры отдают части
            content = "".join(
                p.get("text", "") for p in content if isinstance(p, dict)
            )
        content = (content or "").strip()
        if not content:
            if choice.get("finish_reason") == "length":
                raise LLMError(
                    "Модель израсходовала весь лимит токенов на рассуждения и не дала "
                    "ответ. Увеличьте LLM_MAX_TOKENS."
                )
            raise LLMError("Модель вернула пустой ответ")
        return content
    except (KeyError, IndexError, ValueError) as exc:
        raise LLMError("Неожиданный ответ модели") from exc
