"""ИИ: статус настройки, чат «Агент», диагностика."""
from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..config import settings
from ..deps import get_current_user
from ..models import User
from ..services import llm

router = APIRouter(prefix="/api/ai", tags=["ai"])

# ограничение частоты: user_id -> очередь отметок времени
_hits: dict[int, deque] = defaultdict(deque)

AGENT_SYSTEM_PROMPT = (
    "Ты — помощник внутри CRM системы задач. Отвечай кратко и по делу, по-русски. "
    "Данных CRM у тебя нет: если нужны данные, попроси пользователя уточнить или "
    "подскажи, где их посмотреть в системе. Не выдумывай факты."
)


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatIn(BaseModel):
    messages: list[ChatMessage]


@router.get("/status")
def ai_status(user: User = Depends(get_current_user)):
    return llm.status()


@router.post("/chat")
def ai_chat(data: ChatIn, user: User = Depends(get_current_user)):
    if not llm.is_configured():
        raise HTTPException(status_code=400, detail="ИИ не настроен")

    # лимит запросов на пользователя
    limit = max(1, int(settings.agent_rate_limit))
    now = time.time()
    bucket = _hits[user.id]
    while bucket and now - bucket[0] > 60:
        bucket.popleft()
    if len(bucket) >= limit:
        raise HTTPException(status_code=429, detail="Слишком много запросов, попробуйте через минуту")
    bucket.append(now)

    history = [
        {"role": m.role, "content": m.content}
        for m in data.messages[-30:]
        if m.role in ("user", "assistant") and (m.content or "").strip()
    ]
    if not history:
        raise HTTPException(status_code=400, detail="Пустой запрос")

    messages = [{"role": "system", "content": AGENT_SYSTEM_PROMPT}] + history
    try:
        answer = llm.chat(messages, temperature=0.5, max_tokens=1200)
    except llm.LLMNotConfigured:
        raise HTTPException(status_code=400, detail="ИИ не настроен") from None
    except llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return {"answer": answer}
