"""Работа с файлами хранилища на диске."""
from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Document, Folder

STORAGE_DIRNAME = "storage"
TASK_FOLDER_NAME = "Вложения задач"


def storage_root() -> Path:
    root = settings.data_path / STORAGE_DIRNAME
    root.mkdir(parents=True, exist_ok=True)
    return root


def max_bytes() -> int:
    return max(1, int(settings.max_upload_mb)) * 1024 * 1024


def save_upload(file: UploadFile) -> tuple[str, str, int, str]:
    """Сохранить файл в хранилище. Возвращает (stored_name, filename, size, mime)."""
    content = file.file.read()
    if len(content) > max_bytes():
        raise HTTPException(status_code=413, detail=f"Файл больше {settings.max_upload_mb} МБ")
    now = datetime.now()
    rel_dir = Path(f"{now.year}") / f"{now.month:02d}"
    (storage_root() / rel_dir).mkdir(parents=True, exist_ok=True)
    original = (file.filename or "файл").strip() or "файл"
    ext = Path(original).suffix.lower()
    stored_name = f"{rel_dir.as_posix()}/{uuid.uuid4().hex}{ext}"
    (storage_root() / stored_name).write_bytes(content)
    return stored_name, original, len(content), file.content_type or ""


def resolve_stored(document: Document) -> Path | None:
    """Путь к файлу на диске с проверкой, что он внутри хранилища."""
    if not document.stored_name:
        return None
    root = storage_root().resolve()
    path = (root / document.stored_name).resolve()
    if root not in path.parents and path != root:
        return None
    return path if path.exists() else None


def default_task_folder(db: Session) -> Folder:
    """Папка для файлов, загруженных из карточки задачи."""
    folder = db.scalar(
        select(Folder).where(Folder.name == TASK_FOLDER_NAME, Folder.parent_id.is_(None))
    )
    if folder:
        return folder
    folder = Folder(name=TASK_FOLDER_NAME)
    db.add(folder)
    db.flush()
    return folder
