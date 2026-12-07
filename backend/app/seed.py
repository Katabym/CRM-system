"""Демо-данные при первом запуске: пользователи, проекты, задачи."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import select

from .auth import hash_password
from .database import SessionLocal
from .models import (
    Comment,
    Project,
    Role,
    Task,
    TaskStatus,
    TaskTag,
    User,
    UserStatus,
)
from .timeutil import now_msk, today_msk


def seed_if_empty() -> None:
    db = SessionLocal()
    try:
        if db.scalar(select(User).limit(1)):
            return  # уже есть данные

        # --- пользователи ---
        admin = User(
            full_name="Админов А.А.",
            position="Администратор системы",
            birth_date=date(1990, 5, 12),
            email="admin@crm-demo.ru",
            password_hash=hash_password("admin"),
            role=Role.admin,
            status=UserStatus.active,
        )
        boss = User(
            full_name="Петров П.П.",
            position="Начальник отдела",
            birth_date=date(1985, 3, 20),
            email="boss@crm-demo.ru",
            password_hash=hash_password("boss"),
            role=Role.boss,
            status=UserStatus.active,
        )
        worker1 = User(
            full_name="Иванов И.И.",
            position="Инженер",
            birth_date=date(1995, 8, 1),
            email="worker@crm-demo.ru",
            password_hash=hash_password("worker"),
            role=Role.worker,
            status=UserStatus.active,
        )
        worker2 = User(
            full_name="Сидорова С.С.",
            position="Аналитик",
            birth_date=date(1993, 11, 23),
            email="sidorova@crm-demo.ru",
            password_hash=hash_password("worker"),
            role=Role.worker,
            status=UserStatus.active,
        )
        pending = User(
            full_name="Новиков Н.Н.",
            position="Стажёр",
            birth_date=date(2000, 1, 15),
            email="novikov@crm-demo.ru",
            password_hash=hash_password("worker"),
            role=Role.worker,
            status=UserStatus.pending,
        )
        reserve = User(
            full_name="Резервный Р.Р.",
            position="Инженер",
            birth_date=date(1991, 7, 7),
            email="reserve@crm-demo.ru",
            password_hash=hash_password("worker"),
            role=Role.worker,
            status=UserStatus.reserve,
        )
        manager = User(
            full_name="Управляев У.У.",
            position="Управляющий",
            birth_date=date(1988, 2, 2),
            email="manager@crm-demo.ru",
            password_hash=hash_password("manager"),
            role=Role.manager,
            status=UserStatus.active,
        )
        lawyer = User(
            full_name="Юристова Ю.Ю.",
            position="Юрист",
            birth_date=date(1992, 4, 4),
            email="lawyer@crm-demo.ru",
            password_hash=hash_password("lawyer"),
            role=Role.lawyer,
            status=UserStatus.active,
        )
        accountant = User(
            full_name="Бухгалтерова Б.Б.",
            position="Бухгалтер",
            birth_date=date(1990, 6, 6),
            email="accountant@crm-demo.ru",
            password_hash=hash_password("accountant"),
            role=Role.accountant,
            status=UserStatus.active,
        )
        db.add_all([admin, boss, worker1, worker2, pending, reserve, manager, lawyer, accountant])
        db.flush()

        # --- проекты ---
        p_common = Project(name="Общие", is_default=True)
        p1 = Project(name="Проект_1")
        p2 = Project(name="Проект_2")
        db.add_all([p_common, p1, p2])
        db.flush()

        today = today_msk()

        def mk(project, creator, title, desc, stages, assignees, deadline, tag, status, comment=""):
            t = Task(
                project_id=project.id,
                creator_id=creator.id,
                title=title,
                description=desc,
                stages=stages,
                tag=tag,
                status=status,
                deadline=deadline,
                initiator_comment=comment,
            )
            t.assignees = assignees
            if status == TaskStatus.done:
                t.completed_at = now_msk() - timedelta(days=1)
            return t

        t1 = mk(p_common, boss, "Подготовить квартальный отчёт",
                "Собрать данные по отделу и сформировать отчёт за квартал.",
                "1. Сбор данных\n2. Анализ\n3. Оформление",
                [worker1, worker2], today + timedelta(days=1), TaskTag.urgent,
                TaskStatus.in_progress, "Важно, сроки поджимают.")
        t2 = mk(p1, boss, "Настроить резервное копирование",
                "Настроить ежедневное резервное копирование БД.",
                "1. Выбор инструмента\n2. Настройка\n3. Тест",
                [worker1], today + timedelta(days=5), TaskTag.normal,
                TaskStatus.assigned)
        t3 = mk(p2, worker1, "Обновить документацию по API",
                "Актуализировать описание методов API.",
                "1. Ревизия\n2. Правки",
                [worker2], today - timedelta(days=1), TaskTag.regular,
                TaskStatus.in_progress, "Просрочено, нужно ускориться.")
        t4 = mk(p_common, boss, "Провести инвентаризацию оборудования",
                "Сверить фактическое наличие техники с учётными данными.",
                "1. Сверка\n2. Акт",
                [worker1], today - timedelta(days=3), TaskTag.normal,
                TaskStatus.done)
        t5 = mk(p1, worker2, "Разработать регламент отчётности",
                "Подготовить регламент ежемесячной отчётности.",
                "1. Черновик\n2. Согласование",
                [worker1, worker2], today + timedelta(days=10), TaskTag.regular,
                TaskStatus.assigned)

        db.add_all([t1, t2, t3, t4, t5])
        db.flush()

        db.add_all([
            Comment(task_id=t1.id, author_id=boss.id, text="Прошу ускорить, ждём отчёт."),
            Comment(task_id=t1.id, author_id=worker1.id, text="Принял, готовлю данные."),
            Comment(task_id=t3.id, author_id=worker2.id, text="Начала ревизию документации."),
        ])

        db.commit()
    finally:
        db.close()
