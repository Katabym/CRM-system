"""Подключение к SQLite через SQLAlchemy."""
from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings

engine = create_engine(
    settings.database_url,
    # timeout — сколько ждать снятия блокировки (секунды): планировщик и
    # обработка запросов пишут в SQLite из разных потоков.
    connect_args={"check_same_thread": False, "timeout": 30},
    future=True,
)


@event.listens_for(engine, "connect")
def _sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    """WAL + busy_timeout: параллельные чтение/запись без «database is locked»."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=30000")
    finally:
        cursor.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Создать таблицы, если их ещё нет, и применить миграции схемы."""
    from . import models  # noqa: F401  (регистрация моделей)

    had_db = settings.db_path.exists() and settings.db_path.stat().st_size > 0
    Base.metadata.create_all(bind=engine)

    from .migrations import run_migrations

    # Резервная копия нужна только для уже существующей БД
    run_migrations(engine, make_backup=had_db)
