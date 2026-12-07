"""Дозаполнение письма данными из документов контрагента через ИИ.

Порядок:
* берём документы контрагента и папку договора из карточки объекта;
* считаем отпечаток (id+размер) — пока он не менялся, значения берём из кэша;
* извлекаем текст (PDF/DOCX/XLSX/TXT), обрезаем до LLM_MAX_DOC_CHARS;
* просим модель вернуть JSON только по недостающим полям;
* пустые/невалидные значения не сохраняем как «найдено».
"""
from __future__ import annotations

import hashlib
import json
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import AiExtraction, Contractor, Document, ProjectObject, Task
from . import doc_text, llm
from .storage_files import resolve_stored

logger = logging.getLogger("crm.ai_fill")

MAX_DOCS = 8


def _relevant_docs(db: Session, contractor: Contractor, task: Task) -> list[Document]:
    docs: list[Document] = []
    docs.extend(
        db.scalars(
            select(Document)
            .where(Document.contractor_id == contractor.id)
            .order_by(Document.created_at.desc())
            .limit(MAX_DOCS)
        ).all()
    )
    obj = db.scalar(select(ProjectObject).where(ProjectObject.project_id == task.project_id))
    if obj and obj.contract_folder_id:
        docs.extend(
            db.scalars(
                select(Document)
                .where(Document.folder_id == obj.contract_folder_id)
                .order_by(Document.created_at.desc())
                .limit(MAX_DOCS)
            ).all()
        )
    # договоры и реквизиты — в приоритете
    def rank(d: Document) -> tuple[int, str]:
        name = (d.filename or "").lower()
        priority = 0 if ("договор" in name or "реквизит" in name) else 1
        return (priority, name)

    unique: dict[int, Document] = {}
    for d in docs:
        unique[d.id] = d
    return sorted(unique.values(), key=rank)[:MAX_DOCS]


def _docs_hash(docs: list[Document]) -> str:
    payload = "|".join(f"{d.id}:{d.size}" for d in sorted(docs, key=lambda x: x.id))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _documents_text(docs: list[Document]) -> str:
    parts: list[str] = []
    total = 0
    limit = max(1000, int(settings.llm_max_doc_chars))
    for d in docs:
        path = resolve_stored(d)
        if not path:
            continue
        text = doc_text.extract_text(path)
        if not text.strip():
            continue
        header = f"\n\n=== {d.filename} ===\n"
        chunk = header + text
        if total + len(chunk) > limit:
            chunk = chunk[: max(0, limit - total)]
        parts.append(chunk)
        total += len(chunk)
        if total >= limit:
            break
    return "".join(parts).strip()


def _parse_json(raw: str) -> dict:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return {}
    try:
        data = json.loads(text[start : end + 1])
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def _cached(db: Session, contractor_id: int | None, field: str, docs_hash: str) -> str | None:
    row = db.scalar(
        select(AiExtraction).where(
            AiExtraction.contractor_id == contractor_id,
            AiExtraction.field == field,
            AiExtraction.docs_hash == docs_hash,
        )
    )
    return row.value if row is not None else None


def _store(db: Session, contractor_id: int | None, field: str, docs_hash: str, value: str) -> None:
    row = db.scalar(
        select(AiExtraction).where(
            AiExtraction.contractor_id == contractor_id,
            AiExtraction.field == field,
            AiExtraction.docs_hash == docs_hash,
        )
    )
    if row:
        row.value = value
    else:
        db.add(
            AiExtraction(
                contractor_id=contractor_id, field=field, docs_hash=docs_hash, value=value
            )
        )
    db.commit()


def fill_missing_values(
    db: Session, task: Task, contractor: Contractor | None, missing: list[str]
) -> dict[str, str]:
    """Вернуть значения для недостающих переменных (может быть пустым словарём)."""
    if not missing or not llm.is_configured():
        return {}

    docs = _relevant_docs(db, contractor, task) if contractor else []
    docs_hash = _docs_hash(docs)
    contractor_id = contractor.id if contractor else None

    result: dict[str, str] = {}
    unresolved: list[str] = []
    for field in missing:
        cached = _cached(db, contractor_id, field, docs_hash)
        if cached is None:
            unresolved.append(field)
        elif cached.strip():
            result[field] = cached.strip()

    if not unresolved or not docs:
        return result

    text = _documents_text(docs)
    if not text:
        logger.info("В документах нет текста (возможно, сканы) — ИИ не вызывается")
        return result

    keys = ", ".join(f'"{f}"' for f in unresolved)
    system = (
        "Ты извлекаешь данные из документов для делового письма. "
        "Верни ТОЛЬКО JSON-объект без пояснений и без markdown. "
        f"Ключи строго такие: {keys}. Значения — строки. "
        "Если данных в документах нет — поставь null. Не придумывай значения."
    )
    user = f"Найди значения полей: {', '.join(unresolved)}.\n\nДокументы:\n{text}"

    try:
        raw = llm.chat(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.0,
            max_tokens=1500,
        )
    except (llm.LLMError, llm.LLMNotConfigured) as exc:
        logger.warning("ИИ недоступен: %s", exc)
        return result

    data = _parse_json(raw)
    for field in unresolved:
        value = data.get(field)
        text_value = "" if value is None else str(value).strip()
        # не кэшируем слишком длинные «значения» — похоже на галлюцинацию
        if len(text_value) > 500:
            text_value = text_value[:500]
        _store(db, contractor_id, field, docs_hash, text_value)
        if text_value:
            result[field] = text_value

    return result
