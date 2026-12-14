"""ИИ: статус настройки, чат «Агент» (с вложениями), диагностика."""
from __future__ import annotations

import json
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import get_current_user
from ..models import User
from ..services import agent_chat, chat_files, llm

router = APIRouter(prefix="/api/ai", tags=["ai"])

# ограничение частоты: user_id -> очередь отметок времени
_hits: dict[int, deque] = defaultdict(deque)

def _rate_limit(user: User) -> None:
    limit = max(1, int(settings.agent_rate_limit))
    now = time.time()
    bucket = _hits[user.id]
    while bucket and now - bucket[0] > 60:
        bucket.popleft()
    if len(bucket) >= limit:
        raise HTTPException(status_code=429, detail="Слишком много запросов, попробуйте через минуту")
    bucket.append(now)


def _normalize_history(raw: list) -> list[dict]:
    """Оставить только user/assistant и отбросить пустые сообщения.

    Содержимое может быть строкой или массивом частей (мультимодальное).
    """
    result: list[dict] = []
    for m in raw:
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        if role not in ("user", "assistant"):
            continue
        content = m.get("content")
        if isinstance(content, str):
            if not content.strip():
                continue
        elif isinstance(content, list):
            if not content:
                continue
        else:
            continue
        result.append({"role": role, "content": content})
    return result[-30:]


@router.get("/status")
def ai_status(user: User = Depends(get_current_user)):
    return llm.status()


@router.post("/chat")
async def ai_chat(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not llm.is_configured():
        raise HTTPException(status_code=400, detail="ИИ не настроен")

    ctype = (request.headers.get("content-type") or "").lower()
    files: list[UploadFile] = []

    if "multipart/form-data" in ctype:
        form = await request.form()
        payload = form.get("payload")
        if isinstance(payload, str) and payload.strip():
            try:
                data = json.loads(payload)
            except ValueError:
                raise HTTPException(status_code=400, detail="Некорректный payload") from None
        else:
            data = {"messages": []}
        # request.form() отдаёт starlette UploadFile — проверяем по признакам
        files = [
            v for k, v in form.multi_items()
            if k == "files"
            and hasattr(v, "filename") and hasattr(v, "read")
            and (getattr(v, "filename", "") or "").strip()
        ]
        raw_messages = data.get("messages") or []
    else:
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="Некорректный запрос") from None
        raw_messages = body.get("messages") or []
        data = body

    _rate_limit(user)

    history = _normalize_history(raw_messages)

    built = {"parts": [], "history_parts": [], "attachments": [], "warnings": []}
    if files:
        built = await chat_files.build(files)

    if built["parts"]:
        if history and history[-1]["role"] == "user":
            last = history[-1]
            text = last["content"] if isinstance(last["content"], str) else ""
            content = ([{"type": "text", "text": text}] if text.strip() else []) + built["parts"]
            last["content"] = content
        else:
            history.append({"role": "user", "content": built["parts"]})

    if not history:
        raise HTTPException(status_code=400, detail="Пустой запрос")

    try:
        result = agent_chat.answer(
            db, user, history,
            temperature=0.5,
            max_tokens=max(512, int(settings.llm_max_tokens)),
        )
    except llm.LLMNotConfigured:
        raise HTTPException(status_code=400, detail="ИИ не настроен") from None
    except llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return {
        "answer": result["answer"],
        "used": result.get("used", []),
        "mode": result.get("mode", "tools"),
        "attachments": built["attachments"],
        "history_parts": built["history_parts"],
        "warnings": built["warnings"],
    }
