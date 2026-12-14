"""Задания агента: расчёт расписания, выполнение, доставка отчётов."""
from __future__ import annotations

import calendar as calendar_mod
import json
import logging
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import (
    AgentJob,
    AgentRun,
    Contractor,
    Document,
    Folder,
    NotificationType,
    Project,
    ProjectObject,
    User,
)
from ..timeutil import now_msk, today_msk
from . import channels, llm, llm_models
from .notifier import notify_users
from .storage_files import storage_root

logger = logging.getLogger("crm.agent_jobs")

SCHEDULES = ("monthly", "weekly", "interval", "once")
REPORTS_FOLDER_NAME = "Отчёты агента"
PREVIOUS_REPORT_CHARS = 6000

AGENT_SYSTEM_PROMPT = (
    "Ты — аналитик внутри CRM-системы. Ты выполняешь поручения пользователя и готовишь "
    "отчёт на русском языке. Если включён поиск в интернете — опирайся на актуальные "
    "источники и указывай ссылки на них. Структура отчёта: краткое резюме; затем "
    "разделы с деталями и ссылками; затем краткие выводы «что делать». Не выдумывай "
    "факты: если данных нет, прямо напиши об этом."
)


# ---------------------------------------------------------------------------
# Расписание
# ---------------------------------------------------------------------------

def _month_candidate(year: int, month: int, day: int) -> date:
    last = calendar_mod.monthrange(year, month)[1]
    return date(year, month, min(max(1, day), last))


def compute_next(job: AgentJob, base: date | None = None) -> date | None:
    """Следующая дата запуска строго после base (по умолчанию после сегодня)."""
    day = base or today_msk()
    schedule = (job.schedule or "monthly").strip()

    if schedule == "monthly":
        dom = int(job.day_of_month or 1)
        candidate = _month_candidate(day.year, day.month, dom)
        if candidate <= day:
            year, month = day.year, day.month + 1
            if month > 12:
                year, month = year + 1, 1
            candidate = _month_candidate(year, month, dom)
        return candidate

    if schedule == "weekly":
        target = int(job.day_of_week or 1)  # 1=Пн..7=Вс
        delta = (target - day.isoweekday()) % 7
        if delta == 0:
            delta = 7
        return day + timedelta(days=delta)

    if schedule == "interval":
        step = int(job.interval_days or 1)
        if step <= 0:
            step = 1
        return day + timedelta(days=step)

    if schedule == "once":
        if job.run_date and job.run_date > day:
            return job.run_date
        return None

    return None


def current_next_date(job: AgentJob, base: date | None = None) -> date | None:
    """Для нового/изменённого задания: первая дата запуска после base."""
    day = base or today_msk()
    if (job.schedule or "") == "once":
        if job.run_date and job.run_date >= day:
            return job.run_date
        return None
    return compute_next(job, day)


# ---------------------------------------------------------------------------
# Данные задания
# ---------------------------------------------------------------------------

def parse_ids(raw: str | None) -> list[int]:
    try:
        data = json.loads(raw or "[]")
        if isinstance(data, list):
            return [int(x) for x in data if str(x).lstrip("-").isdigit()]
    except (ValueError, TypeError):
        pass
    return []


def parse_emails(raw: str | None) -> list[str]:
    result: list[str] = []
    for chunk in (raw or "").replace(";", "\n").replace(",", "\n").splitlines():
        value = chunk.strip()
        if value and value not in result:
            result.append(value)
    return result


def job_to_dict(db: Session, job: AgentJob) -> dict:
    project_name = None
    if job.project_id:
        project = db.get(Project, job.project_id)
        project_name = project.name if project else None
    contractor_name = None
    if job.contractor_id:
        contractor = db.get(Contractor, job.contractor_id)
        contractor_name = contractor.name if contractor else None
    return {
        "id": job.id,
        "title": job.title,
        "prompt": job.prompt or "",
        "model": job.model or "",
        "use_web": bool(job.use_web),
        "save_to_storage": bool(job.save_to_storage),
        "schedule": job.schedule or "monthly",
        "day_of_month": job.day_of_month,
        "day_of_week": job.day_of_week,
        "interval_days": job.interval_days,
        "run_date": job.run_date,
        "next_run_date": job.next_run_date,
        "recipient_user_ids": parse_ids(job.recipient_user_ids),
        "recipient_emails": job.recipient_emails or "",
        "project_id": job.project_id,
        "contractor_id": job.contractor_id,
        "is_active": bool(job.is_active),
        "created_by": job.created_by,
        "created_at": job.created_at,
        "last_run_at": job.last_run_at,
        "last_status": job.last_status or "",
        "last_error": job.last_error or "",
        "project_name": project_name,
        "contractor_name": contractor_name,
    }


def run_to_dict(run: AgentRun) -> dict:
    try:
        sources = json.loads(run.sources or "[]")
        if not isinstance(sources, list):
            sources = []
    except (ValueError, TypeError):
        sources = []
    return {
        "id": run.id,
        "job_id": run.job_id,
        "status": run.status,
        "report": run.report or "",
        "sources": sources,
        "cost": float(run.cost or 0),
        "web_searches": int(run.web_searches or 0),
        "error": run.error or "",
        "created_at": run.created_at,
    }


# ---------------------------------------------------------------------------
# Выполнение
# ---------------------------------------------------------------------------

def _context_block(db: Session, job: AgentJob) -> str:
    parts: list[str] = []
    if job.project_id:
        project = db.get(Project, job.project_id)
        if project:
            parts.append(f"Проект: {project.name}")
            obj = db.scalar(
                select(ProjectObject).where(ProjectObject.project_id == project.id)
            )
            if obj:
                fields = []
                if obj.address:
                    fields.append(f"адрес: {obj.address}")
                if obj.kind:
                    fields.append(f"вид: {obj.kind}")
                if obj.area:
                    fields.append(f"площадь: {obj.area} м²")
                if obj.owner:
                    fields.append(f"собственник: {obj.owner}")
                if obj.status_list:
                    fields.append(f"статус: {obj.status_list}")
                if fields:
                    parts.append("Объект: " + "; ".join(fields))
    if job.contractor_id:
        contractor = db.get(Contractor, job.contractor_id)
        if contractor:
            fields = [contractor.name]
            if contractor.identifiers:
                fields.append(f"реквизиты: {contractor.identifiers}")
            if contractor.contacts:
                fields.append(f"контакты: {contractor.contacts}")
            parts.append("Контрагент: " + "; ".join(fields))
    return "\n".join(parts)


def _previous_report(db: Session, job: AgentJob) -> AgentRun | None:
    return db.scalar(
        select(AgentRun)
        .where(AgentRun.job_id == job.id, AgentRun.status == "ok")
        .order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
        .limit(1)
    )


def _build_messages(db: Session, job: AgentJob, previous: AgentRun | None) -> list[dict]:
    lines = [f"Задание: {job.title}", ""]
    if job.prompt:
        lines += ["Поручение:", job.prompt.strip(), ""]
    context = _context_block(db, job)
    if context:
        lines += ["Контекст:", context, ""]
    if previous is not None and (previous.report or "").strip():
        prev_text = previous.report.strip()[:PREVIOUS_REPORT_CHARS]
        prev_date = previous.created_at.strftime("%d.%m.%Y") if previous.created_at else ""
        lines += [
            f"Предыдущий отчёт (от {prev_date}):",
            "<<<",
            prev_text,
            ">>>",
            "",
            "Сравни актуальную информацию с предыдущим отчётом и покажи, что нового, "
            "что изменилось и что утратило силу. Если изменений нет — так и напиши.",
            "",
        ]
    lines.append(
        "Подготовь отчёт на русском языке: краткое резюме, затем разделы с деталями "
        "и ссылками на источники (если они есть), затем выводы «что делать»."
    )
    return [
        {"role": "system", "content": AGENT_SYSTEM_PROMPT},
        {"role": "user", "content": "\n".join(lines)},
    ]


def _spent_today(db: Session) -> float:
    today = today_msk()
    start = datetime.combine(today, datetime.min.time())
    rows = db.scalars(select(AgentRun.cost).where(AgentRun.created_at >= start)).all()
    return sum(float(x or 0) for x in rows)


def _save_report_to_storage(db: Session, job: AgentJob, report: str, run_at: datetime) -> Document | None:
    try:
        root = storage_root()
        rel_dir = Path(str(run_at.year)) / f"{run_at.month:02d}"
        (root / rel_dir).mkdir(parents=True, exist_ok=True)
        short_title = job.title.strip()[:120] or "Отчёт"
        filename = f"Отчёт агента — {short_title} — {run_at.strftime('%Y-%m-%d')}.md"
        stored = f"{rel_dir.as_posix()}/{uuid.uuid4().hex}.md"
        text = f"# {job.title}\n\nДата: {run_at.strftime('%d.%m.%Y %H:%M')}\n\n{report}\n"
        (root / stored).write_text(text, encoding="utf-8")

        folder = None
        if job.project_id:
            folder = db.scalar(
                select(Folder).where(
                    Folder.project_id == job.project_id, Folder.parent_id.is_(None)
                )
            )
        if folder is None:
            folder = db.scalar(
                select(Folder).where(
                    Folder.name == REPORTS_FOLDER_NAME, Folder.parent_id.is_(None)
                )
            )
            if folder is None:
                folder = Folder(name=REPORTS_FOLDER_NAME)
                db.add(folder)
                db.flush()

        doc = Document(
            folder_id=folder.id,
            filename=filename,
            stored_name=stored,
            size=len(text.encode("utf-8")),
            mime="text/markdown",
            description="Отчёт задания агента",
            project_id=job.project_id,
            uploaded_by=job.created_by,
            created_at=run_at,
        )
        db.add(doc)
        db.flush()
        return doc
    except Exception as exc:  # noqa: BLE001
        logger.warning("Не удалось сохранить отчёт задания %s в хранилище: %s", job.id, exc)
        return None


def _deliver(db: Session, job: AgentJob, report: str, run_at: datetime) -> dict:
    subject = f"Отчёт агента: {job.title}"
    text = (
        f"Задание агента: {job.title}\n"
        f"Дата: {run_at.strftime('%d.%m.%Y %H:%M')}\n\n"
        f"{report}"
    )
    emails = parse_emails(job.recipient_emails)
    users: list[User] = []
    ids = parse_ids(job.recipient_user_ids)
    if ids:
        users = list(db.scalars(select(User).where(User.id.in_(ids))).all())
    for user in users:
        if user.email and user.email not in emails:
            emails.append(user.email)

    emails_sent = 0
    for addr in emails:
        status = channels.send_email(addr, subject, text)
        if channels.is_sent(status):
            emails_sent += 1

    telegram_sent = 0
    for user in users:
        if user.telegram_chat_id:
            status = channels.send_telegram(user.telegram_chat_id, text)
            if status == channels.STATUS_SENT:
                telegram_sent += 1

    return {
        "emails": len(emails),
        "emails_sent": emails_sent,
        "telegram_sent": telegram_sent,
    }


def _notify_author(db: Session, job: AgentJob, text: str, subject: str, actor_id: int | None) -> None:
    if not job.created_by:
        return
    if actor_id is not None and actor_id == job.created_by:
        return  # ручной запуск — результат виден в интерфейсе
    author = db.get(User, job.created_by)
    if not author:
        return
    notify_users(
        db,
        [author],
        NotificationType.agent_report,
        text,
        task_id=None,
        email_subject=subject,
    )


def _record_error(
    db: Session, job: AgentJob, error: str, run_at: datetime, actor_id: int | None
) -> AgentRun:
    manual = actor_id is not None
    run = AgentRun(
        job_id=job.id, status="error", report="", sources="[]", cost=0.0,
        web_searches=0, error=error, created_at=run_at,
    )
    db.add(run)
    job.last_run_at = run_at
    job.last_status = "error"
    job.last_error = error[:2000]
    if not manual:
        job.fail_count = int(job.fail_count or 0) + 1
        if job.fail_count < 3:
            job.next_run_date = today_msk() + timedelta(days=1)  # повтор на следующий день
        else:
            job.fail_count = 0
            job.next_run_date = compute_next(job, job.next_run_date or today_msk())
        if job.schedule == "once":
            # разовое задание не повторяем после трёх неудач
            if job.fail_count == 0:
                job.next_run_date = None
            else:
                job.next_run_date = today_msk() + timedelta(days=1)
    db.commit()
    db.refresh(run)
    _notify_author(
        db, job,
        f"Не удалось выполнить задание агента «{job.title}»: {error}",
        "CRM: ошибка задания агента", actor_id,
    )
    return run


def run_job(db: Session, job: AgentJob, actor_id: int | None = None) -> dict:
    """Выполнить задание. actor_id — кто нажал «Выполнить сейчас» (None — планировщик)."""
    manual = actor_id is not None
    run_at = now_msk()

    if not llm.is_configured():
        run = _record_error(db, job, "ИИ не настроен", run_at, actor_id)
        return {"ok": False, "error": run.error, "run": run_to_dict(run)}

    spent = _spent_today(db)
    limit = float(settings.agent_daily_limit_rub)
    if limit > 0 and spent >= limit:
        error = (
            f"Дневной лимит расходов на задания агента исчерпан "
            f"({spent:.2f} ₽ из {limit:.2f} ₽). Попробуйте завтра."
        )
        run = _record_error(db, job, error, run_at, actor_id)
        return {"ok": False, "error": error, "run": run_to_dict(run)}

    previous = _previous_report(db, job)
    messages = _build_messages(db, job, previous)
    plugins = [{"id": "web", "engine": "yandex", "max_results": 10}] if job.use_web else None
    model = (job.model or "").strip() or llm_models.default_model_id(db) or None
    try:
        response = llm.chat_full(
            messages,
            temperature=0.3,
            max_tokens=max(1500, int(settings.llm_max_tokens)),
            model=model,
            plugins=plugins,
        )
    except llm.LLMNotConfigured:
        run = _record_error(db, job, "ИИ не настроен", run_at, actor_id)
        return {"ok": False, "error": run.error, "run": run_to_dict(run)}
    except llm.LLMError as exc:
        run = _record_error(db, job, str(exc), run_at, actor_id)
        return {"ok": False, "error": run.error, "run": run_to_dict(run)}
    except Exception as exc:  # noqa: BLE001
        logger.exception("Ошибка выполнения задания %s", job.id)
        run = _record_error(db, job, f"Внутренняя ошибка: {exc}", run_at, actor_id)
        return {"ok": False, "error": run.error, "run": run_to_dict(run)}

    report = (response.get("content") or "").strip()
    max_chars = max(1000, int(settings.agent_report_max_chars))
    if len(report) > max_chars:
        report = report[:max_chars].rstrip() + "\n…[отчёт обрезан]"
    cost = float(response.get("cost") or 0)
    sources = response.get("sources") or []

    run = AgentRun(
        job_id=job.id,
        status="ok",
        report=report,
        sources=json.dumps(sources, ensure_ascii=False),
        cost=cost,
        web_searches=int(response.get("web_searches") or 0),
        error="",
        created_at=run_at,
    )
    db.add(run)
    db.flush()

    delivery = _deliver(db, job, report, run_at)
    saved_doc = None
    if job.save_to_storage:
        saved_doc = _save_report_to_storage(db, job, report, run_at)

    job.last_run_at = run_at
    job.last_status = "ok"
    job.last_error = ""
    job.fail_count = 0
    if not manual:
        base = job.next_run_date or today_msk()
        job.next_run_date = compute_next(job, base)

    db.commit()
    db.refresh(run)
    db.refresh(job)

    if cost > float(settings.agent_job_max_rub) > 0:
        logger.warning(
            "Задание %s: стоимость запуска %.2f ₽ превысила лимит %.2f ₽",
            job.id, cost, float(settings.agent_job_max_rub),
        )

    _notify_author(
        db, job,
        f"Агент подготовил отчёт по заданию «{job.title}» "
        f"(стоимость {cost:.2f} ₽, поисков: {int(response.get('web_searches') or 0)}).",
        "CRM: агент подготовил отчёт", actor_id,
    )

    return {
        "ok": True,
        "run": run_to_dict(run),
        "delivery": delivery,
        "saved_document_id": saved_doc.id if saved_doc else None,
    }


def run_due_jobs(db: Session) -> int:
    """Запустить задания, у которых наступила дата (вызывается планировщиком)."""
    today = today_msk()
    jobs = db.scalars(
        select(AgentJob).where(
            AgentJob.is_active.is_(True),
            AgentJob.next_run_date.is_not(None),
            AgentJob.next_run_date <= today,
        )
    ).all()
    count = 0
    for job in jobs:
        try:
            result = run_job(db, job, actor_id=None)
            if result.get("ok"):
                count += 1
        except Exception as exc:  # noqa: BLE001
            logger.error("Ошибка задания агента %s: %s", job.id, exc)
            db.rollback()
    return count
