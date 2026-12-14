"""Уведомления и привязка Telegram."""
from __future__ import annotations

import random
import string

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import get_current_user
from ..models import Notification, User
from ..schemas import NotificationOut, TelegramLinkOut

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("", response_model=list[NotificationOut])
def list_notifications(
    limit: int = Query(30, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    items = db.scalars(
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return items


@router.get("/unread-count")
def unread_count(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Точное число непрочитанных (не ограничено первой страницей списка)."""
    count = db.scalar(
        select(func.count(Notification.id)).where(
            Notification.user_id == user.id, Notification.is_read.is_(False)
        )
    ) or 0
    return {"unread": int(count)}


@router.post("/read-all", status_code=204)
def mark_all_read(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.is_read.is_(False))
        .values(is_read=True)
    )
    db.commit()


@router.post("/{notif_id}/read", status_code=204)
def mark_read(notif_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    notif = db.get(Notification, notif_id)
    if not notif or notif.user_id != user.id:
        raise HTTPException(status_code=404, detail="Уведомление не найдено")
    notif.is_read = True
    db.commit()


@router.post("/telegram-link", response_model=TelegramLinkOut)
def telegram_link(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Генерирует код привязки. Пользователь отправляет /start <код> боту."""
    code = "".join(random.choices(string.ascii_uppercase + string.digits, k=8))
    user.telegram_link_code = code
    db.commit()
    bot_hint = "вашему боту" 
    return TelegramLinkOut(
        code=code,
        bot_username=None,
        instructions=(
            f"Откройте Telegram-бота и отправьте команду:\n/start {code}\n"
            "После этого уведомления будут приходить и в Telegram."
        ),
    )


@router.post("/telegram-unlink", status_code=204)
def telegram_unlink(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    user.telegram_chat_id = None
    user.telegram_link_code = None
    db.commit()
