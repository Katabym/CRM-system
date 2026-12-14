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


def _parse_annotations(message: dict) -> list[dict]:
    """Источники из ответа (Polza/OpenAI annotations → [{url, title}])."""
    result: list[dict] = []
    seen: set[str] = set()
    for ann in message.get("annotations") or []:
        if not isinstance(ann, dict):
            continue
        citation = ann.get("url_citation") or ann
        url = str(citation.get("url") or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        result.append({"url": url, "title": str(citation.get("title") or url)})
    return result


def list_models() -> list[str]:
    """Список ID чат-моделей у провайдера (для проверки при подключении)."""
    base = (settings.llm_base_url or "").strip().rstrip("/")
    if not base:
        raise LLMNotConfigured("Не задан LLM_BASE_URL")
    headers = {"Accept-Language": "ru"}
    if (settings.llm_api_key or "").strip():
        headers["Authorization"] = f"Bearer {settings.llm_api_key}"
    kwargs: dict = {"timeout": httpx.Timeout(20.0, connect=10.0)}
    proxy = (settings.llm_proxy or "").strip()
    if proxy:
        kwargs["proxy"] = proxy
    try:
        resp = httpx.get(f"{base}/models", params={"type": "chat"}, headers=headers, **kwargs)
    except Exception as exc:  # noqa: BLE001
        raise LLMError(f"Нет связи с провайдером моделей: {exc}") from exc
    if resp.status_code != 200:
        raise LLMError(f"Провайдер моделей вернул ошибку {resp.status_code}")
    try:
        data = resp.json()
    except ValueError as exc:
        raise LLMError("Неожиданный ответ списка моделей") from exc
    items = data.get("data") if isinstance(data, dict) else data
    result: list[str] = []
    for item in items or []:
        if isinstance(item, dict) and item.get("id"):
            result.append(str(item["id"]))
    return result


def chat_full(
    messages: list[dict],
    temperature: float = 0.2,
    max_tokens: int = 1500,
    *,
    model: str | None = None,
    plugins: list[dict] | None = None,
    tools: list[dict] | None = None,
) -> dict:
    """Запрос к модели. Возвращает ответ, usage, стоимость и источники."""
    if not is_configured():
        raise LLMNotConfigured("ИИ не настроен")

    base = settings.llm_base_url.rstrip("/")
    url = f"{base}/chat/completions"
    payload: dict = {
        "model": (model or settings.llm_model).strip(),
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if plugins:
        payload["plugins"] = plugins
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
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
        tool_calls = message.get("tool_calls") or []
        if not content and not tool_calls:
            if choice.get("finish_reason") == "length":
                raise LLMError(
                    "Модель израсходовала весь лимит токенов на рассуждения и не дала "
                    "ответ. Увеличьте LLM_MAX_TOKENS."
                )
            raise LLMError("Модель вернула пустой ответ")
    except (KeyError, IndexError, ValueError) as exc:
        raise LLMError("Неожиданный ответ модели") from exc

    usage = data.get("usage") or {}
    cost = 0.0
    raw_cost = usage.get("cost_rub", usage.get("cost"))
    try:
        cost = float(raw_cost) if raw_cost is not None else 0.0
    except (TypeError, ValueError):
        cost = 0.0
    web_searches = 0
    try:
        web_searches = int((usage.get("server_tool_use") or {}).get("web_search_requests") or 0)
    except (TypeError, ValueError):
        web_searches = 0

    return {
        "content": content,
        "usage": usage,
        "cost": cost,
        "web_searches": web_searches,
        "model": payload["model"],
        "sources": _parse_annotations(message),
        "finish_reason": choice.get("finish_reason"),
        "tool_calls": tool_calls,
        "raw_message": message,
    }


def chat(
    messages: list[dict],
    temperature: float = 0.2,
    max_tokens: int = 1500,
    *,
    model: str | None = None,
) -> str:
    """Запрос к модели. Возвращает текст ответа."""
    return chat_full(
        messages, temperature=temperature, max_tokens=max_tokens, model=model
    )["content"]
