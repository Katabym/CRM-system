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
from pathlib import Path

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


def _m004_storage_from_attachments(conn: Connection) -> None:
    """Перенести старые вложения задач в Хранилище.

    Таблицы folders/documents/task_documents создаёт create_all.
    Файлы копируются в data/storage/ГГГГ/ММ/.
    """
    import shutil
    import uuid

    from .config import settings

    if not _table_exists(conn, "attachments") or not _table_exists(conn, "documents"):
        return

    rows = conn.execute(
        text("select id, task_id, filename, path, size, created_at from attachments order by id")
    ).fetchall()
    if not rows:
        return

    folder = conn.execute(
        text("select id from folders where name='Вложения задач' and parent_id is null")
    ).fetchone()
    if folder:
        folder_id = folder[0]
    else:
        cur = conn.execute(
            text(
                "insert into folders (name, parent_id, created_by, created_at) "
                "values ('Вложения задач', NULL, NULL, :t)"
            ),
            {"t": datetime.now()},
        )
        folder_id = cur.lastrowid

    storage_root = settings.data_path / "storage"
    moved = 0
    for att_id, task_id, filename, path, size, created_at in rows:
        stored = ""
        src = Path(path) if path else None
        if src and src.exists():
            try:
                year = (created_at or datetime.now().strftime("%Y"))[:4] if isinstance(created_at, str) else str(datetime.now().year)
                month = None
                if isinstance(created_at, str) and len(created_at) >= 7:
                    month = created_at[5:7]
                month = month or f"{datetime.now().month:02d}"
                ext = src.suffix.lower()
                rel_dir = Path(year) / month
                (storage_root / rel_dir).mkdir(parents=True, exist_ok=True)
                stored_name = f"{rel_dir.as_posix()}/{uuid.uuid4().hex}{ext}"
                shutil.copy2(src, storage_root / stored_name)
                stored = stored_name
            except Exception:  # noqa: BLE001
                stored = ""

        cur = conn.execute(
            text(
                "insert into documents (folder_id, filename, stored_name, size, mime, description,"
                " project_id, contractor_id, uploaded_by, created_at) "
                "values (:folder_id, :filename, :stored, :size, '', :descr, NULL, NULL, NULL, :created_at)"
            ),
            {
                "folder_id": folder_id,
                "filename": filename or "файл",
                "stored": stored,
                "size": size or 0,
                "descr": "Перенесено из вложений задачи",
                "created_at": created_at or datetime.now(),
            },
        )
        doc_id = cur.lastrowid
        conn.execute(
            text("insert or ignore into task_documents (task_id, document_id) values (:t, :d)"),
            {"t": task_id, "d": doc_id},
        )
        moved += 1

    if moved:
        logger.info("Миграция: в Хранилище перенесено вложений: %s", moved)


def _m005_task_mailing(conn: Connection) -> None:
    """Поля задач-рассылок."""
    for column, ddl in (
        ("kind", "VARCHAR(10) NOT NULL DEFAULT 'normal'"),
        ("mailing_template_id", "INTEGER"),
        ("mailing_channel", "VARCHAR(20) NOT NULL DEFAULT ''"),
        ("mailing_source", "VARCHAR(20) NOT NULL DEFAULT 'contractors'"),
        ("mailing_recipients", "TEXT NOT NULL DEFAULT ''"),
        ("mailing_vars", "TEXT NOT NULL DEFAULT ''"),
    ):
        _add_column(conn, "tasks", column, ddl)


def _m006_object_status_rename(conn: Connection) -> None:
    """Статус объекта «Консервация» переименован в «Не используется»."""
    if not _table_exists(conn, "project_objects"):
        return
    rows = conn.execute(
        text("select id, status_list from project_objects where status_list like '%Консервация%'")
    ).fetchall()
    for obj_id, status_list in rows:
        parts = [s for s in (status_list or "").split(";") if s]
        new_parts = ["Не используется" if p == "Консервация" else p for p in parts]
        conn.execute(
            text("update project_objects set status_list = :s where id = :i"),
            {"s": ";".join(new_parts), "i": obj_id},
        )


def _m007_task_cancelled(conn: Connection) -> None:
    """Статус «Задача снята»: дата снятия. Тип status уже вмещает значение."""
    _add_column(conn, "tasks", "cancelled_at", "DATETIME")
    if "cancelled_at" in _columns(conn, "tasks"):
        conn.execute(
            text(
                "update tasks set cancelled_at = coalesce(completed_at, created_at) "
                "where status = 'cancelled' and cancelled_at is null"
            )
        )


def _m008_project_folders(conn: Connection) -> None:
    """Корневая папка хранилища привязывается к проекту (folders.project_id)."""
    _add_column(conn, "folders", "project_id", "INTEGER")
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS ix_folders_project_id ON folders (project_id)")
    )
    # Связываем уже существующие корневые папки с одноимёнными проектами
    projects = conn.execute(text("select id, name from projects")).fetchall()
    for pid, name in projects:
        folder = conn.execute(
            text(
                "select id from folders where project_id is null and parent_id is null "
                "and name = :n order by id limit 1"
            ),
            {"n": name},
        ).fetchone()
        if folder:
            conn.execute(
                text("update folders set project_id = :p where id = :f"),
                {"p": pid, "f": folder[0]},
            )


def _m009_project_root_folders(conn: Connection) -> None:
    """Создать корневую папку объекта для каждого проекта, у которого её нет."""
    if not _table_exists(conn, "projects") or not _table_exists(conn, "folders"):
        return
    projects = conn.execute(text("select id, name from projects")).fetchall()
    for pid, name in projects:
        linked = conn.execute(
            text("select id from folders where project_id = :p and parent_id is null limit 1"),
            {"p": pid},
        ).fetchone()
        if linked:
            continue
        # может, уже есть корневая папка с таким названием без привязки
        same = conn.execute(
            text(
                "select id from folders where project_id is null and parent_id is null "
                "and name = :n order by id limit 1"
            ),
            {"n": name},
        ).fetchone()
        if same:
            conn.execute(
                text("update folders set project_id = :p where id = :f"),
                {"p": pid, "f": same[0]},
            )
        else:
            conn.execute(
                text(
                    "insert into folders (name, parent_id, project_id, created_by, created_at) "
                    "values (:n, null, :p, null, :t)"
                ),
                {"n": name, "p": pid, "t": datetime.now()},
            )


def _m010_llm_models(conn: Connection) -> None:
    """Модели ИИ: выбранная модель у пользователя и стартовая запись из настроек."""
    _add_column(conn, "users", "llm_model_id", "INTEGER")
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS ix_users_llm_model_id ON users (llm_model_id)")
    )
    if not _table_exists(conn, "llm_models"):
        return
    count = conn.execute(text("select count(*) from llm_models")).fetchone()[0]
    model = (settings.llm_model or "").strip()
    if not count and model:
        conn.execute(
            text(
                "insert into llm_models (model_id, title, is_active, created_by, created_at) "
                "values (:m, :m, 1, null, :t)"
            ),
            {"m": model, "t": datetime.now()},
        )


Migration = tuple[int, str, Callable[[Connection], None]]

MIGRATIONS: list[Migration] = [
    (1, "users.phone", _m001_user_phone),
    (2, "notifications без uq_notif_dedup + sent_sms", _m002_notifications_dedup),
    (3, "tasks: статус assigned + поля регулярности", _m003_task_status_and_recurrence),
    (4, "attachments -> Хранилище", _m004_storage_from_attachments),
    (5, "tasks: поля рассылки", _m005_task_mailing),
    (6, "статус объекта: Консервация -> Не используется", _m006_object_status_rename),
    (7, "tasks: статус «Задача снята» (cancelled_at)", _m007_task_cancelled),
    (8, "folders: привязка корневой папки к проекту", _m008_project_folders),
    (9, "folders: корневая папка объекта для каждого проекта", _m009_project_root_folders),
    (10, "llm_models + users.llm_model_id", _m010_llm_models),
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
