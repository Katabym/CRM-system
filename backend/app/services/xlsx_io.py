"""Экспорт и импорт xlsx (openpyxl)."""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import (
    RECURRENCE_LABELS_RU,
    Project,
    Recurrence,
    Role,
    Task,
    TaskStatus,
    TaskTag,
    User,
    UserStatus,
)

# Русские подписи ролей и статусов сотрудника (для выгрузки/импорта)
ROLE_RU = {
    Role.worker: "Работник",
    Role.lawyer: "Юрист",
    Role.accountant: "Бухгалтер",
    Role.boss: "Руководитель",
    Role.manager: "Управляющий",
    Role.admin: "Админ",
}
ROLE_FROM_RU = {v.lower(): k for k, v in ROLE_RU.items()}
ROLE_FROM_RU.update({"начальник": Role.boss, "администратор": Role.admin})
STATUS_USER_RU = {
    UserStatus.pending: "Ожидает подтверждения",
    UserStatus.active: "Активен",
    UserStatus.reserve: "Резерв",
}
STATUS_USER_FROM_RU = {v.lower(): k for k, v in STATUS_USER_RU.items()}

# Русские подписи статусов и тегов
STATUS_RU = {
    TaskStatus.assigned: "Назначено",
    TaskStatus.in_progress: "В работе",
    TaskStatus.done: "Завершена",
    TaskStatus.cancelled: "Задача снята",
}
TAG_RU = {
    TaskTag.urgent: "Срочная",
    TaskTag.normal: "Обычная",
    TaskTag.regular: "Регулярная",
}
STATUS_FROM_RU = {v.lower(): k for k, v in STATUS_RU.items()}
# старые названия статусов из прежних таблиц
STATUS_FROM_RU.update({"не назначена": TaskStatus.assigned, "назначена": TaskStatus.assigned})
TAG_FROM_RU = {v.lower(): k for k, v in TAG_RU.items()}

# Заголовки — совместимы с исходными Google-таблицами
HEADERS = [
    "Дата",
    "Инициатор",
    "Название задачи",
    "Ответственный за выполнение",
    "Дедлайн",
    "Реализация задачи",
    "Комментарии инициатора",
    "Статус",
    "Периодичность",
    "Проект",
    "Дата постановки",
    "Регулярность",
]

HEADER_FILL = PatternFill("solid", fgColor="2E7D5B")
HEADER_FONT = Font(color="FFFFFF", bold=True)


def _write_header(ws):
    ws.append(HEADERS)
    for cell in ws[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(vertical="center", horizontal="center")
    widths = [14, 24, 40, 30, 13, 40, 30, 14, 12, 18, 16, 22]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = w


def _task_row(task: Task) -> list:
    assignees = ", ".join(a.full_name for a in task.assignees)
    recurrence = ""
    if task.recurrence and task.recurrence != Recurrence.none:
        recurrence = RECURRENCE_LABELS_RU.get(task.recurrence, "")
        if task.recurrence == Recurrence.interval and task.recurrence_days:
            recurrence = f"каждые {task.recurrence_days} дн."
        if not task.recurrence_active:
            recurrence += " (остановлено)"
    return [
        task.created_at.strftime("%Y-%m-%d") if task.created_at else "",
        task.creator.full_name if task.creator else "",
        task.title,
        assignees,
        task.deadline.isoformat() if task.deadline else "",
        task.stages or task.description,
        task.initiator_comment or "",
        STATUS_RU.get(task.status, ""),
        TAG_RU.get(task.tag, ""),
        task.project.name if task.project else "",
        task.created_at.strftime("%Y-%m-%d") if task.created_at else "",
        recurrence,
    ]


def export_tasks_to_xlsx(
    db: Session,
    tasks: list[Task],
    path: Path,
    title: str = "Задачи",
) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31] or "Задачи"
    _write_header(ws)
    for task in tasks:
        ws.append(_task_row(task))
    wb.save(path)
    return path


# ---------------- Импорт ----------------
def _parse_date(value) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%Y.%m.%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _map_enum(text: str, mapping: dict, default):
    if not text:
        return default
    return mapping.get(str(text).strip().lower(), default)


def import_tasks_from_xlsx(
    db: Session,
    xlsx_path: Path,
    default_project: Project,
    creator: User,
) -> dict:
    """Импортирует задачи. Ожидает листы как отдельные проекты:
    имя листа = проект (кроме проекта по умолчанию, если лист назван 'Общие')."""
    wb = load_workbook(xlsx_path, data_only=True)
    created = 0
    projects_created = 0
    skipped = 0

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        # проект по имени листа
        project = db.scalar(select(Project).where(Project.name == sheet_name))
        if project is None:
            project = Project(name=sheet_name)
            db.add(project)
            db.flush()
            projects_created += 1

        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        # найти строку заголовка (там где есть "Суть" или "задач")
        header_idx = 0
        for i, row in enumerate(rows[:5]):
            joined = " ".join(str(c).lower() for c in row if c)
            if "суть" in joined or "задач" in joined:
                header_idx = i
                break
        header = [str(c).strip().lower() if c else "" for c in rows[header_idx]]

        def col(*keys):
            for idx, h in enumerate(header):
                if any(k in h for k in keys):
                    return idx
            return None

        c_date = col("дата")
        c_creator = col("кто поставил", "поставил", "инициатор")
        c_title = col("название", "суть", "задач")
        c_assignee = col("ответствен")
        c_deadline = col("дедлайн")
        c_stages = col("реализац", "этап", "действи")
        c_comment = col("коммент")
        c_status = col("статус")
        c_tag = col("тег", "периодичност")

        for row in rows[header_idx + 1:]:
            def get(idx):
                if idx is None or idx >= len(row):
                    return None
                return row[idx]

            title = get(c_title)
            if not title or str(title).strip() == "":
                skipped += 1
                continue

            creator_name = str(get(c_creator) or "").strip()
            creator_user = db.scalar(select(User).where(User.full_name == creator_name)) if creator_name else None

            task = Task(
                project_id=project.id,
                creator_id=(creator_user.id if creator_user else creator.id),
                title=str(title).strip(),
                description=str(get(c_stages) or "").strip(),
                stages=str(get(c_stages) or "").strip(),
                initiator_comment=str(get(c_comment) or "").strip(),
                status=_map_enum(get(c_status), STATUS_FROM_RU, TaskStatus.assigned),
                tag=_map_enum(get(c_tag), TAG_FROM_RU, TaskTag.normal),
                deadline=_parse_date(get(c_deadline)),
            )
            # ответственные по ФИО
            assignee_text = str(get(c_assignee) or "").strip()
            if assignee_text:
                names = [n.strip() for n in assignee_text.replace(";", ",").split(",") if n.strip()]
                users = []
                for n in names:
                    u = db.scalar(select(User).where(User.full_name == n))
                    if u:
                        users.append(u)
                task.assignees = users

            created_date = _parse_date(get(c_date))
            if created_date:
                task.created_at = datetime.combine(created_date, datetime.min.time())

            db.add(task)
            created += 1

    db.commit()
    return {
        "tasks_created": created,
        "projects_created": projects_created,
        "skipped": skipped,
    }


def export_employees_to_xlsx(db: Session, path: Path) -> Path:
    users = db.scalars(select(User).order_by(User.full_name)).all()
    wb = Workbook()
    ws = wb.active
    ws.title = "Сотрудники"
    ws.append(["ФИО", "Должность", "Дата рождения", "Email", "Телефон", "Роль", "Статус"])
    for cell in ws[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
    for u in users:
        ws.append([
            u.full_name,
            u.position,
            u.birth_date.isoformat() if u.birth_date else "",
            u.email,
            u.phone or "",
            ROLE_RU.get(u.role, u.role.value),
            STATUS_USER_RU.get(u.status, u.status.value),
        ])
    for i, w in enumerate([26, 24, 16, 30, 18, 16, 14], start=1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = w
    wb.save(path)
    return path
