"""Конфигурация приложения, читается из .env через pydantic-settings."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Каталог backend/
BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Приложение
    secret_key: str = "change-me"
    access_token_expire_minutes: int = 720
    public_base_url: str = "http://127.0.0.1:8000"
    host: str = "127.0.0.1"
    port: int = 8000
    data_dir: str = "../data"
    seed_demo: int = 1

    # Email
    mail_mode: str = "log"  # log | smtp
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "CRM <noreply@example.com>"
    smtp_tls: int = 1
    smtp_ssl: int = 0   # 1 — подключение через SMTP_SSL (порт 465), тогда SMTP_TLS не нужен

    # Telegram
    telegram_bot_token: str = ""
    telegram_mode: str = "polling"  # polling | webhook
    telegram_webapp_url: str = "http://127.0.0.1:8000"
    telegram_webhook_base: str = ""
    # Прокси для доступа к Telegram API (например socks5://127.0.0.1:10808).
    # Пусто — без прокси (нужен прямой доступ к Telegram).
    telegram_proxy: str = ""

    # ---- SMS (заготовка, по умолчанию пишет в лог) ----
    sms_provider: str = "log"          # log | smsru | smsc (реальный пока не реализован)
    sms_api_key: str = ""
    sms_sender: str = ""
    sms_notify_employees: int = 0      # 1 — дублировать уведомления сотрудникам по SMS

    # ---- Загрузка файлов ----
    max_upload_mb: int = 20

    # ---- ИИ (OpenAI-совместимый API) ----
    # Значения задаются в backend/.env (файл не попадает в git).
    llm_base_url: str = ""        # например https://polza.ai/api/v1
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout: int = 60
    llm_proxy: str = ""           # socks5://127.0.0.1:10808 при необходимости
    llm_max_doc_chars: int = 60000
    # Максимум токенов ответа в чате «Агент». Reasoning-модели тратят часть
    # лимита на рассуждения, поэтому значение должно быть с запасом.
    llm_max_tokens: int = 2500
    agent_rate_limit: int = 20    # запросов в минуту на пользователя

    # ---- Вложения в чате «Агент» ----
    chat_attach_max_mb: int = 10       # максимальный размер одного файла
    chat_attach_total_mb: int = 15     # суммарный размер бинарных вложений в запросе

    # ---- Задания агента по расписанию ----
    agent_job_max_rub: float = 20.0    # ориентир стоимости одного запуска
    agent_daily_limit_rub: float = 100.0  # максимум расходов на задания в день
    agent_report_max_chars: int = 60000   # обрезка отчёта до сохранения

    @property
    def data_path(self) -> Path:
        raw = Path(self.data_dir)
        # Абсолютный путь (например /var/lib/crm/data) используем как есть,
        # относительный — от каталога backend/.
        p = (raw if raw.is_absolute() else (BASE_DIR / raw)).resolve()
        p.mkdir(parents=True, exist_ok=True)
        (p / "uploads").mkdir(exist_ok=True)
        (p / "exports").mkdir(exist_ok=True)
        return p

    @property
    def db_path(self) -> Path:
        return self.data_path / "crm.db"

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.db_path.as_posix()}"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
