"""Подключённые модели ИИ: список, модель по умолчанию и выбор пользователя."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import LlmModel, User


def list_models(db: Session) -> list[LlmModel]:
    return list(
        db.scalars(
            select(LlmModel).order_by(LlmModel.is_active.desc(), LlmModel.title, LlmModel.id)
        ).all()
    )


def active_model(db: Session) -> LlmModel | None:
    rows = list_models(db)
    for row in rows:
        if row.is_active:
            return row
    return rows[0] if rows else None


def default_model_id(db: Session) -> str:
    """ID модели по умолчанию: активная из списка или модель из настроек."""
    row = active_model(db)
    if row:
        return row.model_id
    return (settings.llm_model or "").strip()


def user_model_row(db: Session, user: User | None) -> LlmModel | None:
    """Строка модели, которая будет использована для пользователя."""
    if user is not None and user.llm_model_id:
        row = db.get(LlmModel, user.llm_model_id)
        if row:
            return row
    return active_model(db)


def user_model(db: Session, user: User | None) -> tuple[str, int | None]:
    """(ID модели для запроса, id строки llm_models или None)."""
    row = user_model_row(db, user)
    if row:
        return row.model_id, row.id
    return (settings.llm_model or "").strip(), None
