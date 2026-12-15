"""Системные проверки: состояние почты и тестовая отправка письма."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from ..config import settings
from ..deps import get_current_user, require_management
from ..models import User
from ..services import channels
from ..timeutil import now_msk

router = APIRouter(prefix="/api/system", tags=["system"])


@router.get("/mail-status")
def mail_status(user: User = Depends(get_current_user)):
    """Как настроена почта (без пароля)."""
    return {
        "mode": settings.mail_mode,
        "host": settings.smtp_host,
        "port": settings.smtp_port,
        "ssl": bool(int(settings.smtp_ssl or 0)),
        "tls": bool(int(settings.smtp_tls or 0)),
        "user": settings.smtp_user,
        "from": settings.smtp_from,
        "real_send": settings.mail_mode == "smtp" and bool(settings.smtp_host),
    }


@router.post("/test-email")
def test_email(payload: dict | None = None, user: User = Depends(require_management)):
    """Отправить тестовое письмо (руководство). Адрес — из запроса или свой."""
    to = str((payload or {}).get("to") or "").strip() or user.email
    subject = "CRM: тестовое письмо"
    body = (
        "Это тестовое письмо из CRM.\n\n"
        f"Дата: {now_msk().strftime('%d.%m.%Y %H:%M')}\n"
        f"SMTP: {settings.smtp_host}:{settings.smtp_port} "
        f"({'SSL' if int(settings.smtp_ssl or 0) else 'STARTTLS' if int(settings.smtp_tls or 0) else 'без шифрования'})\n"
        f"Режим отправки: {settings.mail_mode}\n\n"
        "Если вы получили это письмо — почта настроена верно."
    )
    status = channels.send_email(to, subject, body)
    real = settings.mail_mode == "smtp" and bool(settings.smtp_host)
    return {
        "ok": channels.is_sent(status),
        "status": status,
        "to": to,
        "mode": settings.mail_mode,
        "real_send": real,
    }
