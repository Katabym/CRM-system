"""ИИ: статус настройки, чат «Агент» (с вложениями), диагностика."""
from __future__ import annotations

import json
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import get_current_user, require_management
from ..models import LlmModel, User
from ..schemas import LlmModelIn, LlmModelOut, LlmModelUpdate, LlmSelectIn
from ..services import agent_chat, chat_files, llm, llm_models, polza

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


# ---------------------------------------------------------------------------
# Модели ИИ и баланс Polza.ai
# ---------------------------------------------------------------------------

@router.get("/models")
def get_models(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    models = llm_models.list_models(db)
    row = llm_models.user_model_row(db, user)
    selected_id = row.id if row else None
    selected_model = row.model_id if row else (settings.llm_model or "").strip()
    return {
        "models": [LlmModelOut.model_validate(m).model_dump() for m in models],
        "selected_id": selected_id,
        "selected_model": selected_model,
    }


@router.post("/models", response_model=LlmModelOut, status_code=201)
def add_model(
    data: LlmModelIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_management),
):
    model_id = data.model_id.strip()
    if not model_id:
        raise HTTPException(status_code=400, detail="Введите ID модели")
    if db.scalar(select(LlmModel).where(LlmModel.model_id == model_id)):
        raise HTTPException(status_code=409, detail="Эта модель уже подключена")

    if not (settings.llm_base_url or "").strip():
        raise HTTPException(status_code=400, detail="Не задан LLM_BASE_URL в backend/.env")
    try:
        available = llm.list_models()
    except llm.LLMNotConfigured as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except llm.LLMError as exc:
        raise HTTPException(
            status_code=502, detail=f"Не удалось проверить модель у провайдера: {exc}"
        ) from exc
    if available and model_id not in available:
        raise HTTPException(
            status_code=400,
            detail=f"Модель «{model_id}» не найдена у провайдера. Проверьте ID модели.",
        )

    has_active = db.scalar(
        select(LlmModel).where(LlmModel.is_active.is_(True)).limit(1)
    ) is not None
    row = LlmModel(
        model_id=model_id,
        title=(data.title or "").strip() or model_id,
        is_active=not has_active,
        created_by=user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.patch("/models/{row_id}", response_model=LlmModelOut)
def update_model(
    row_id: int,
    data: LlmModelUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_management),
):
    row = db.get(LlmModel, row_id)
    if not row:
        raise HTTPException(status_code=404, detail="Модель не найдена")
    if data.title is not None:
        row.title = data.title.strip() or row.title
    if data.is_active:
        for other in db.scalars(select(LlmModel)).all():
            other.is_active = other.id == row.id
    db.commit()
    db.refresh(row)
    return row


@router.delete("/models/{row_id}", status_code=204)
def delete_model(
    row_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_management),
):
    row = db.get(LlmModel, row_id)
    if not row:
        raise HTTPException(status_code=404, detail="Модель не найдена")
    db.execute(update(User).where(User.llm_model_id == row_id).values(llm_model_id=None))
    db.delete(row)
    db.commit()


@router.post("/models/select")
def select_model(
    data: LlmSelectIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if data.id is None:
        user.llm_model_id = None
    else:
        row = db.get(LlmModel, data.id)
        if not row:
            raise HTTPException(status_code=404, detail="Модель не найдена")
        user.llm_model_id = row.id
    db.commit()
    model_id, row_id = llm_models.user_model(db, user)
    return {"selected_id": row_id, "selected_model": model_id}


@router.get("/polza")
def polza_summary(
    refresh: bool = False,
    user: User = Depends(require_management),
):
    """Баланс Polza.ai, расходы ключа и генерации за сегодня (руководство)."""
    return polza.summary(force=refresh)
