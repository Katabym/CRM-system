"""Зависимости FastAPI: текущий пользователь и проверка прав."""
from __future__ import annotations

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from .auth import decode_token
from .database import get_db
from .models import (
    ADMIN_ROLES,
    MANAGEMENT_ROLES,
    REFERENCE_DELETE_ROLES,
    Role,
    User,
    UserStatus,
)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Не авторизован")
    user_id = decode_token(token)
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Недействительный токен")
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Пользователь не найден")
    if user.status != UserStatus.active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Учётная запись неактивна")
    return user


# ---------------------------------------------------------------------------
# Проверки по группам ролей (см. models.MANAGEMENT_ROLES / ADMIN_ROLES)
# ---------------------------------------------------------------------------

def is_management(user: User) -> bool:
    """Руководство: Руководитель, Управляющий, Админ."""
    return user.role in MANAGEMENT_ROLES


def is_admin(user: User) -> bool:
    """Админ: назначение ролей, импорт, создание сотрудников."""
    return user.role in ADMIN_ROLES


def can_delete_reference(user: User) -> bool:
    """Удаление справочников: контрагенты, документы, шаблоны (все, кроме работника)."""
    return user.role in REFERENCE_DELETE_ROLES


def require_management(user: User = Depends(get_current_user)) -> User:
    if not is_management(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Недостаточно прав")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if not is_admin(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Недостаточно прав")
    return user


def require_role(min_role: Role):
    """Устаревшая проверка «не ниже роли». Оставлена для совместимости.

    Новый код должен использовать require_management / require_admin.
    """
    def checker(user: User = Depends(get_current_user)) -> User:
        if min_role in ADMIN_ROLES and not is_admin(user):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Недостаточно прав")
        if min_role in MANAGEMENT_ROLES and not is_management(user):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Недостаточно прав")
        return user

    return checker


# Старое имя, использовалось в services/*.py
def is_boss_or_admin(user: User) -> bool:
    return is_management(user)
