"""Подстановки в шаблонах писем.

Простая замена ``{{Переменная}}`` по словарю. Никакого исполняемого
шаблонизатора — это защита от инъекций в текст.
"""
from __future__ import annotations

import re
from datetime import date

PLACEHOLDER_RE = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")

# Доступные переменные: (ключ, описание)
VARIABLES: list[tuple[str, str]] = [
    ("Наименование", "название контрагента"),
    ("ИНН", "ИНН / ОГРН / паспортные данные контрагента"),
    ("Адрес", "адрес контрагента"),
    ("Телефон", "телефон контрагента"),
    ("Email", "email контрагента"),
    ("Контактные лица", "контактные лица контрагента"),
    ("Объект.Адрес", "адрес объекта проекта"),
    ("Объект.Площадь", "площадь объекта"),
    ("Размер ОП", "размер ОП из карточки объекта"),
    ("Размер АП", "размер АП из карточки объекта"),
    ("Срок оплаты АП", "срок оплаты АП"),
    ("Индексация АП", "индексация АП"),
    ("Реквизиты договора", "номер и дата договора"),
    ("Дата окончания договора", "дата окончания договора аренды"),
    ("Задача.Название", "название задачи"),
    ("Задача.Описание", "описание задачи"),
    ("Дедлайн", "дедлайн задачи"),
    ("Сегодня", "сегодняшняя дата"),
    ("Месяц", "текущий месяц и год"),
]


def known_keys() -> list[str]:
    return [k for k, _ in VARIABLES]


def placeholders_in(text: str) -> list[str]:
    """Какие переменные встречаются в тексте."""
    found: list[str] = []
    for m in PLACEHOLDER_RE.finditer(text or ""):
        key = m.group(1).strip()
        if key and key not in found:
            found.append(key)
    return found


def render(text: str, context: dict[str, str]) -> tuple[str, list[str]]:
    """Подставить значения. Возвращает (текст, список незаполненных переменных)."""
    missing: list[str] = []

    def repl(m: re.Match) -> str:
        key = m.group(1).strip()
        value = context.get(key)
        if value is None or str(value).strip() == "":
            if key not in missing:
                missing.append(key)
            return ""
        return str(value).strip()

    return PLACEHOLDER_RE.sub(repl, text or ""), missing


def fmt_date(value: date | None) -> str:
    if not value:
        return ""
    return value.strftime("%d.%m.%Y")


def build_context(task, contractor=None, project_obj=None, extra: dict | None = None) -> dict[str, str]:
    """Собрать значения переменных из задачи, контрагента и карточки объекта."""
    from ..timeutil import today_msk

    ctx: dict[str, str] = {}
    if contractor is not None:
        ctx.update(
            {
                "Наименование": contractor.name or "",
                "ИНН": contractor.identifiers or "",
                "Адрес": contractor.address or "",
                "Телефон": contractor.phone or "",
                "Email": contractor.email or "",
                "Контактные лица": contractor.contacts or "",
            }
        )
    if project_obj is not None:
        ctx.update(
            {
                "Объект.Адрес": project_obj.address or "",
                "Объект.Площадь": f"{project_obj.area:g}" if project_obj.area else "",
                "Размер ОП": project_obj.op_size or "",
                "Размер АП": project_obj.ap_size or "",
                "Срок оплаты АП": project_obj.ap_payment_term or "",
                "Индексация АП": project_obj.ap_indexation or "",
                "Реквизиты договора": project_obj.contract_details or "",
                "Дата окончания договора": fmt_date(project_obj.contract_end_date),
            }
        )
    if task is not None:
        ctx.update(
            {
                "Задача.Название": task.title or "",
                "Задача.Описание": task.description or "",
                "Дедлайн": fmt_date(task.deadline),
            }
        )
    today = today_msk()
    ctx["Сегодня"] = fmt_date(today)
    ctx["Месяц"] = today.strftime("%m.%Y")
    if extra:
        for key, value in extra.items():
            if value is not None and str(value).strip():
                ctx[str(key)] = str(value)
    return ctx
