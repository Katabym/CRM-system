"""Диалог с агентом: вызов инструментов чтения CRM и запасной режим поиска.

Схема: модель может вызывать инструменты (функции из agent_tools), получает их
результат и отвечает. Не больше MAX_TOOL_STEPS шагов. Если выбранная модель не
поддерживает вызов инструментов (ошибка 400) — сервер сам ищет данные по
ключевым словам вопроса и подкладывает их в контекст.
"""
from __future__ import annotations

import json
import logging
import re

from sqlalchemy.orm import Session

from ..config import settings
from ..models import User
from . import agent_tools, llm, llm_models

logger = logging.getLogger("crm.agent_chat")

MAX_TOOL_STEPS = 4
MAX_TOOL_RESULT_CHARS = 12000

AGENT_SYSTEM_PROMPT = (
    "Ты — помощник внутри CRM системы задач. Отвечай кратко и по делу, по-русски. "
    "У тебя есть инструменты только для ЧТЕНИЯ данных CRM: задачи, контрагенты, "
    "документы хранилища, объекты проектов, журнал писем. Если вопрос касается данных "
    "CRM — обязательно найди и прочитай их через инструменты, прежде чем отвечать; "
    "не выдумывай факты. Если пользователь просит создать, изменить или удалить данные — "
    "объясни, что ты можешь только читать, и предложи готовый текст или шаги для "
    "ручного внесения. Когда ссылаешься на найденное, укажи номер и название задачи, "
    "контрагента или документа. Если к сообщению приложены файлы, их содержимое "
    "передаётся вместе с текстом: используй его в ответе и ссылайся на конкретные места."
)

_SEARCH_TOOLS = ("search_tasks", "search_contractors", "search_documents", "search_messages")


def _dedupe(items: list[str]) -> list[str]:
    result: list[str] = []
    for item in items:
        if item and item not in result:
            result.append(item)
    return result


def _tools_unsupported(exc: Exception) -> bool:
    text = str(exc).lower()
    if "400" in text and ("tool" in text or "function" in text or "неизвестн" in text):
        return True
    return "does not support tools" in text or "tools are not supported" in text


def _last_user_text(history: list[dict]) -> str:
    for message in reversed(history):
        if message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = [
                str(p.get("text") or "")
                for p in content
                if isinstance(p, dict) and p.get("type") == "text"
            ]
            return " ".join(parts)
    return ""


def _fallback(
    db: Session, user: User, history: list[dict], temperature: float, max_tokens: int,
    model: str | None = None,
) -> dict:
    """Модель без поддержки инструментов: ищем данные по словам вопроса."""
    last_text = _last_user_text(history)
    words = re.findall(r"[A-Za-zА-Яа-яЁё0-9]{3,}", last_text)[:8]
    query = " ".join(words) or last_text.strip()[:120]

    blocks: list[str] = []
    used: list[str] = []
    if query:
        for tool_name in _SEARCH_TOOLS:
            result = agent_tools.execute_tool(
                tool_name, {"query": query, "limit": 5}, db, user
            )
            if isinstance(result, dict) and not result.get("error") and result.get("found"):
                used.append(agent_tools.describe_result(tool_name, {"query": query}, result))
                blocks.append(
                    f"{tool_name}: "
                    + json.dumps(result, ensure_ascii=False, default=str)[:3000]
                )

    messages: list[dict] = [{"role": "system", "content": AGENT_SYSTEM_PROMPT}]
    if blocks:
        messages.append(
            {
                "role": "system",
                "content": (
                    "Данные CRM, найденные на сервере по запросу пользователя "
                    "(только чтение):\n" + "\n".join(blocks)
                ),
            }
        )
    messages += history
    text = llm.chat(messages, temperature=temperature, max_tokens=max_tokens, model=model)
    return {"answer": text, "used": _dedupe(used), "mode": "fallback"}


def answer(
    db: Session,
    user: User,
    history: list[dict],
    temperature: float = 0.5,
    max_tokens: int | None = None,
    model: str | None = None,
) -> dict:
    """Получить ответ агента с доступом к данным CRM (только чтение)."""
    tokens = max_tokens or max(512, int(settings.llm_max_tokens))
    if not model:
        try:
            model, _ = llm_models.user_model(db, user)
        except Exception:  # noqa: BLE001
            model = None
    messages: list[dict] = [{"role": "system", "content": AGENT_SYSTEM_PROMPT}] + history
    used: list[str] = []
    last_content = ""

    for step in range(MAX_TOOL_STEPS):
        use_tools = step < MAX_TOOL_STEPS - 1
        try:
            response = llm.chat_full(
                messages,
                temperature=temperature,
                max_tokens=tokens,
                model=model,
                tools=agent_tools.TOOLS_SCHEMA if use_tools else None,
            )
        except llm.LLMError as exc:
            if step == 0 and use_tools and _tools_unsupported(exc):
                logger.info(
                    "Модель не поддерживает вызов инструментов (%s) — поиск по запросу", exc
                )
                return _fallback(db, user, history, temperature, tokens, model)
            raise

        last_content = response.get("content") or ""
        tool_calls = response.get("tool_calls") or []
        if not tool_calls:
            return {"answer": last_content, "used": _dedupe(used), "mode": "tools"}

        messages.append(
            {
                "role": "assistant",
                "content": last_content,
                "tool_calls": tool_calls,
            }
        )
        for call in tool_calls:
            function = call.get("function") or {}
            name = str(function.get("name") or "")
            raw_args = function.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
            except ValueError:
                args = {}
            if not isinstance(args, dict):
                args = {}
            result = agent_tools.execute_tool(name, args, db, user)
            label = agent_tools.describe_result(name, args, result)
            if label:
                used.append(label)
            text = json.dumps(result, ensure_ascii=False, default=str)
            if len(text) > MAX_TOOL_RESULT_CHARS:
                text = text[:MAX_TOOL_RESULT_CHARS] + "…"
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": str(call.get("id") or ""),
                    "content": text,
                }
            )

    if last_content.strip():
        return {"answer": last_content, "used": _dedupe(used), "mode": "tools"}
    raise llm.LLMError("Модель не смогла сформировать ответ")
