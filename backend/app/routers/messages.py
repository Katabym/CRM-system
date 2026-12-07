"""Журнал писем (вкладка «Письма»)."""
from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import Message, MessageStatus, User
from ..schemas import MessageOut, MessagePage

router = APIRouter(prefix="/api/messages", tags=["messages"])


@router.get("", response_model=MessagePage)
def list_messages(
    channel: list[str] | None = Query(None),
    status: list[MessageStatus] | None = Query(None),
    q: str | None = Query(None, description="поиск по получателю и теме"),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(Message)
    if channel:
        stmt = stmt.where(Message.channel.in_(channel))
    if status:
        stmt = stmt.where(Message.status.in_(status))
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Message.recipient.ilike(like), Message.subject.ilike(like)))
    if date_from:
        stmt = stmt.where(Message.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        stmt = stmt.where(Message.created_at <= datetime.combine(date_to, datetime.max.time()))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.order_by(Message.created_at.desc()).offset((page - 1) * size).limit(size)
    ).all()
    return MessagePage(items=items, total=total, page=page, size=size)


@router.get("/{message_id}", response_model=MessageOut)
def get_message(
    message_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    msg = db.get(Message, message_id)
    if not msg:
        raise HTTPException(status_code=404, detail="Письмо не найдено")
    return msg
