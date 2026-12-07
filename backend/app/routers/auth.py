"""Регистрация, вход, текущий профиль."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import create_access_token, hash_password, verify_password
from ..database import get_db
from ..deps import get_current_user
from ..models import Role, User, UserStatus
from ..schemas import LoginIn, RegisterIn, TokenOut, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=201)
def register(data: RegisterIn, db: Session = Depends(get_db)):
    exists = db.scalar(select(User).where(User.email == data.email))
    if exists:
        raise HTTPException(status_code=409, detail="Пользователь с таким email уже существует")
    user = User(
        full_name=data.full_name,
        position=data.position,
        birth_date=data.birth_date,
        email=data.email,
        password_hash=hash_password(data.password),
        phone=(data.phone or "").strip() or None,
        role=Role.worker,
        status=UserStatus.pending,  # ждёт подтверждения начальником/админом
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _login(email: str, password: str, db: Session) -> TokenOut:
    user = db.scalar(select(User).where(User.email == email))
    if not user or not verify_password(password, user.password_hash):
        raise HTTPException(status_code=401, detail="Неверный email или пароль")
    if user.status == UserStatus.pending:
        raise HTTPException(status_code=403, detail="Учётная запись ожидает подтверждения")
    if user.status == UserStatus.reserve:
        raise HTTPException(status_code=403, detail="Учётная запись в резерве, доступ отключён")
    token = create_access_token(user.id)
    return TokenOut(access_token=token, user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenOut)
def login(data: LoginIn, db: Session = Depends(get_db)):
    return _login(data.email, data.password, db)


@router.post("/token", response_model=TokenOut)
def login_form(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    # Совместимость с OAuth2 (Swagger): username = email
    return _login(form.username, form.password, db)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/bot-link")
def bot_link(payload: dict, db: Session = Depends(get_db)):
    """Привязка Telegram: бот передаёт код привязки и chat_id.
    Возвращает токен для сессии бота."""
    code = (payload.get("code") or "").strip()
    chat_id = str(payload.get("chat_id") or "").strip()
    if not code or not chat_id:
        raise HTTPException(status_code=400, detail="Нужны code и chat_id")
    user = db.scalar(select(User).where(User.telegram_link_code == code))
    if not user:
        raise HTTPException(status_code=404, detail="Код не найден")
    user.telegram_chat_id = chat_id
    user.telegram_link_code = None
    db.commit()
    db.refresh(user)
    if user.status != UserStatus.active:
        raise HTTPException(status_code=403, detail="Учётная запись неактивна")
    token = create_access_token(user.id)
    return {"access_token": token, "full_name": user.full_name, "role": user.role.value}
