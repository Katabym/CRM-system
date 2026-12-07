"""Файлы, приложенные к сообщению чата «Агент».

Преобразует загруженные файлы в части контента для OpenAI-совместимого API:

* документы с текстовым слоем (PDF, DOCX, XLSX, TXT, CSV, MD) — извлекаем текст
  и отправляем как текст. Работает с любой моделью и не раздувает запрос;
* изображения — ``image_url`` с data URL (нужна модель со зрением);
* аудио — ``input_audio`` в base64;
* прочие файлы (а также сканы PDF без текста) — ``file`` с base64 data URL.

Возвращается словарь с частями для текущего запроса и «историей» — тем, что
имеет смысл сохранить в диалоге на будущие ходы (извлечённый текст, а для
бинарных вложений — короткая пометка).
"""
from __future__ import annotations

import base64
import logging
import os
import tempfile
from pathlib import Path

from fastapi import HTTPException, UploadFile

from ..config import settings
from . import doc_text

logger = logging.getLogger("crm.chat_files")

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
AUDIO_EXT = {".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac"}
AUDIO_FORMATS = {
    ".mp3": "mp3",
    ".wav": "wav",
    ".ogg": "ogg",
    ".m4a": "m4a",
    ".flac": "flac",
    ".aac": "aac",
}
MIME_BY_EXT = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".m4a": "audio/mp4",
}


def _fmt_size(size: int) -> str:
    if size < 1024:
        return f"{size} Б"
    if size < 1024 * 1024:
        return f"{size / 1024:.0f} КБ".replace(".", ",")
    return f"{size / (1024 * 1024):.1f} МБ".replace(".", ",")


def _kind(ext: str) -> str:
    if ext in IMAGE_EXT:
        return "image"
    if ext in AUDIO_EXT:
        return "audio"
    if ext in doc_text.SUPPORTED_EXT:
        return "document"
    return "file"


def _extract_text(name: str, ext: str, data: bytes) -> str:
    """Текст документа через временный файл (doc_text работает с путём)."""
    path = None
    try:
        fd, path = tempfile.mkstemp(suffix=ext or ".bin")
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        return doc_text.extract_text(Path(path))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Не удалось извлечь текст из «%s»: %s", name, exc)
        return ""
    finally:
        if path:
            try:
                os.unlink(path)
            except OSError:
                pass


async def build(files: list[UploadFile]) -> dict:
    """Собрать части сообщения из загруженных файлов.

    Возвращает:
      parts         — части контента для текущего запроса;
      history_parts — части, которые стоит сохранить в истории диалога;
      attachments   — описание вложений для интерфейса;
      warnings      — предупреждения для пользователя.
    """
    parts: list[dict] = []
    history_parts: list[dict] = []
    attachments: list[dict] = []
    warnings: list[str] = []

    per_max = max(1, int(settings.chat_attach_max_mb)) * 1024 * 1024
    total_max = max(1, int(settings.chat_attach_total_mb)) * 1024 * 1024
    text_budget = max(1000, int(settings.llm_max_doc_chars))
    binary_total = 0

    for f in files:
        name = (getattr(f, "filename", "") or "файл").strip() or "файл"
        ext = Path(name).suffix.lower()
        try:
            data = await f.read()
        except Exception:  # noqa: BLE001
            warnings.append(f"«{name}»: не удалось прочитать файл")
            continue
        size = len(data)
        if size == 0:
            warnings.append(f"«{name}»: пустой файл — пропущен")
            continue
        if size > per_max:
            raise HTTPException(
                status_code=413,
                detail=f"«{name}» больше {settings.chat_attach_max_mb} МБ",
            )

        kind = _kind(ext)

        # --- Документ: пробуем извлечь текст ---
        if kind == "document":
            text = (_extract_text(name, ext, data) or "").strip()
            if text:
                clipped = text[:text_budget] if text_budget > 0 else ""
                if not clipped:
                    warnings.append(f"«{name}»: исчерпан лимит текста — файл не передан")
                    attachments.append(
                        {"name": name, "size": size, "kind": kind, "status": "skip",
                         "note": "лимит текста исчерпан"}
                    )
                    continue
                text_budget -= len(clipped)
                chunk = {"type": "text", "text": f"Файл «{name}»:\n{clipped}"}
                parts.append(chunk)
                history_parts.append(chunk)
                note = "текст прочитан"
                if len(text) > len(clipped):
                    note += f", обрезано до {len(clipped)} символов"
                attachments.append(
                    {"name": name, "size": size, "kind": kind, "status": "ok", "note": note}
                )
                continue
            # текста нет (скан) — попробуем отправить как файл
            warnings.append(
                f"«{name}»: текст не извлечён (возможно, скан без текстового слоя) — "
                "файл передан модели как есть"
            )
            kind = "file"

        # --- Бинарные вложения ---
        if kind in ("image", "file", "audio"):
            binary_total += size
            if binary_total > total_max:
                raise HTTPException(
                    status_code=413,
                    detail=f"Суммарный размер вложений больше {settings.chat_attach_total_mb} МБ",
                )
            b64 = base64.b64encode(data).decode("ascii")
            mime = MIME_BY_EXT.get(ext) or (getattr(f, "content_type", "") or "application/octet-stream")

            if kind == "image":
                parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}})
                history_parts.append(
                    {"type": "text", "text": f"[Изображение «{name}», {_fmt_size(size)}]"}
                )
                note = "изображение передано модели (нужна модель со зрением)"
            elif kind == "audio":
                parts.append(
                    {"type": "input_audio",
                     "input_audio": {"data": b64, "format": AUDIO_FORMATS.get(ext, "mp3")}}
                )
                history_parts.append(
                    {"type": "text", "text": f"[Аудио «{name}», {_fmt_size(size)}]"}
                )
                note = "аудио передано модели"
            else:
                parts.append(
                    {"type": "file",
                     "file": {"filename": name, "file_data": f"data:{mime};base64,{b64}"}}
                )
                history_parts.append(
                    {"type": "text", "text": f"[Файл «{name}», {_fmt_size(size)}]"}
                )
                note = "передан как файл"

            attachments.append(
                {"name": name, "size": size, "kind": kind, "status": "ok", "note": note}
            )

    return {
        "parts": parts,
        "history_parts": history_parts,
        "attachments": attachments,
        "warnings": warnings,
    }
