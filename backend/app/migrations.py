"""Пошаговые миграции схемы SQLite.

``Base.metadata.create_all()`` создаёт только отсутствующие таблицы и не меняет
существующие. Поэтому изменения, которые нельзя выразить через
``ALTER TABLE ... ADD COLUMN`` (например, удаление UNIQUE-ограничения),
описаны здесь.

Каждая миграция выполняется один раз: текущая версия хранится в таблице
``schema_version``. Перед первой миграцией на существующей БД автоматически
делается резервная копия файла БД.
"""
from __future__ import annotations

import logging
import shutil
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from .config import settings

logger = logging.getLogger("crm.migrations")

# ---------------------------------------------------------------------------
# Вспомогательные функции
# ---------------------------------------------------------------------------

def _table_exists(conn: Connection, table: str) -> bool:
    row = conn.execute(
        text("SELECT name FROM sqlite_master WHERE type='table' AND name=:n"), {"n": table}
    ).fetchone()
    return row is not None


def _columns(conn: Connection, table: str) -> set[str]:
    if not _table_exists(conn, table):
        return set()
    rows = conn.execute(text(f'PRAGMA table_info("{table}")')).fetchall()
    return {row[1] for row in rows}


def _table_sql(conn: Connection, table: str) -> str:
    row = conn.execute(
        text("SELECT sql FROM sqlite_master WHERE type='table' AND name=:n"), {"n": table}
    ).fetchone()
    return (row[0] or "") if row else ""


def _add_column(conn: Connection, table: str, column: str, ddl: str) -> None:
    """Добавить колонку, если её ещё нет."""
    if column in _columns(conn, table):
        return
    conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN {column} {ddl}'))
    logger.info("Миграция: добавлена колонка %s.%s", table, column)


# ---------------------------------------------------------------------------
# Миграции
# ---------------------------------------------------------------------------

def _m001_user_phone(conn: Connection) -> None:
    """Телефон пользователя для SMS-канала."""
    _add_column(conn, "users", "phone", "VARCHAR(40)")


def _m002_notifications_dedup(conn: Connection) -> None:
    """Убрать UNIQUE(user_id, task_id, type, message) и добавить sent_sms.

    Уникальный индекс мешал уведомлениям об изменениях задачи: два разных
    изменения могут дать одинаковый текст. Дубли дедлайновых напоминаний
    теперь отсекаются в коде (services/notifier.py).
    """
    if not _table_exists(conn, "notifications"):
        return

    sql = _table_sql(conn, "notifications")
    cols = _columns(conn, "notifications")
    needs_sms = "sent_sms" not in cols
    has_unique = "uq_notif_dedup" in sql
    if not needs_sms and not has_unique:
        return  # уже в актуальном виде (свежая БД)

    old_cols = cols
    conn.execute(text("DROP TABLE IF EXISTS notifications_new"))
    conn.execute(
        text(
            """
            CREATE TABLE notifications_new (
                id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                task_id INTEGER,
                type VARCHAR(24) NOT NULL,
                message TEXT NOT NULL,
                created_at DATETIME NOT NULL,
                is_read BOOLEAN NOT NULL,
                sent_email BOOLEAN NOT NULL,
                sent_telegram BOOLEAN NOT NULL,
                sent_sms BOOLEAN NOT NULL DEFAULT 0,
                PRIMARY KEY (id),
                FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
                FOREIGN KEY(task_id) REFERENCES tasks (id) ON DELETE CASCADE
            )
            """
        )
    )
    transfer = [
        c
        for c in (
            "id",
            "user_id",
            "task_id",
            "type",
            "message",
            "created_at",
            "is_read",
            "sent_email",
            "sent_telegram",
        )
        if c in old_cols
    ]
    cols_list = ", ".join(transfer)
    sms_expr = "sent_sms" if "sent_sms" in old_cols else "0"
    conn.execute(
        text(
            f"INSERT INTO notifications_new ({cols_list}, sent_sms) "
            f"SELECT {cols_list}, {sms_expr} FROM notifications"
        )
    )
    conn.execute(text("DROP TABLE notifications"))
    conn.execute(text("ALTER TABLE notifications_new RENAME TO notifications"))
    logger.info("Миграция: таблица notifications пересоздана без uq_notif_dedup")


def _m003_task_status_and_recurrence(conn: Connection) -> None:
    """Статус «Назначено» вместо «Не назначена» + поля регулярных задач."""
    for column, ddl in (
        ("recurrence", "VARCHAR(10) NOT NULL DEFAULT 'none'"),
        ("recurrence_days", "INTEGER"),
        ("series_id", "INTEGER"),
        ("next_run_date", "DATE"),
        ("recurrence_active", "BOOLEAN NOT NULL DEFAULT 1"),
    ):
        _add_column(conn, "tasks", column, ddl)

    if "status" in _columns(conn, "tasks"):
        updated = conn.execute(
            text("UPDATE tasks SET status='assigned' WHERE status='unassigned'")
        ).rowcount
        if updated:
            logger.info("Миграция: %s задач переведены в статус «Назначено»", updated)

    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_tasks_series_id ON tasks (series_id)"))


Migration = tuple[int, str, Callable[[Connection], None]]

MIGRATIONS: list[Migration] = [
    (1, "users.phone", _m001_user_phone),
    (2, "notifications без uq_notif_dedup + sent_sms", _m002_notifications_dedup),
    (3, "tasks: статус assigned + поля регулярности", _m003_task_status_and_recurrence),
]


# ---------------------------------------------------------------------------
# Движок миграций
# ---------------------------------------------------------------------------

def _ensure_version_table(conn: Connection) -> None:
    conn.execute(
        text(
            "CREATE TABLE IF NOT EXISTS schema_version ("
            "version INTEGER NOT NULL, applied_at DATETIME NOT NULL)"
        )
    )


def _current_version(conn: Connection) -> int:
    row = conn.execute(text("SELECT MAX(version) FROM schema_version")).fetchone()
    return int(row[0]) if row and row[0] is not None else 0


def _backup_db() -> None:
    """Копия файла БД перед миграциями."""
    src = settings.db_path
    if not src.exists() or src.stat().st_size == 0:
        return
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dst = src.with_name(f"{src.name}.bak-{stamp}")
    shutil.copy2(src, dst)
    logger.info("Перед миграциями создана резервная копия БД: %s", dst)


def run_migrations(engine: Engine, make_backup: bool = True) -> int:
    """Применить непримененные миграции. Возвращает новую версию схемы."""
    with engine.connect() as conn:
        _ensure_version_table(conn)
        conn.commit()
        current = _current_version(conn)

    pending = [m for m in MIGRATIONS if m[0] > current]
    if not pending:
        return current

    if make_backup:
        _backup_db()

    for version, name, func in sorted(pending, key=lambda m: m[0]):
        with engine.begin() as conn:
            func(conn)
            conn.execute(
                text("INSERT INTO schema_version (version, applied_at) VALUES (:v, :t)"),
                {"v": version, "t": datetime.now()},
            )
        logger.info("Применена миграция %s: %s", version, name)

    with engine.connect() as conn:
        new_version = _current_version(conn)
    logger.info("Схема БД обновлена до версии %s", new_version)
    return new_version
