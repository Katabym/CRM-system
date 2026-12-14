"""Telegram-бот CRM (aiogram 3, polling).

Возможности:
- авторизация по email/паролю,
- регистрация (с ожиданием подтверждения руководителем),
- привязка Telegram к аккаунту по коду из панели,
- список задач, где пользователь ответственный (или создатель),
- детали задачи,
- переход в панель через WebApp (miniapp) — только если URL https,
- для начальника/админа — xlsx-отчёт за текущий месяц или за период.
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path

import httpx
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    BufferedInputFile,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    WebAppInfo,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

# импортируем настройки из backend/app (запуск из каталога backend)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("crm.bot")

API_BASE = os.environ.get("CRM_API_BASE", "http://127.0.0.1:8000")
MANAGEMENT_ROLES = {"boss", "manager", "admin"}
ADMIN_ROLES = {"admin"}

STATUS_RU = {
    "assigned": "Назначено",
    "in_progress": "В работе",
    "done": "Завершена",
    "cancelled": "Задача снята",
}
TAG_RU = {"urgent": "Срочная", "normal": "Обычная", "regular": "Регулярная"}
ROLE_RU = {
    "worker": "Работник",
    "lawyer": "Юрист",
    "accountant": "Бухгалтер",
    "boss": "Руководитель",
    "manager": "Управляющий",
    "admin": "Админ",
}

router = Router()

# chat_id -> {"token": str, "role": str, "full_name": str}
sessions: dict[int, dict] = {}


class Reg(StatesGroup):
    full_name = State()
    position = State()
    birth_date = State()
    email = State()
    password = State()


# ---------- клиент API ----------
_client: httpx.AsyncClient | None = None


def client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(base_url=API_BASE, timeout=30)
    return _client


async def api(method: str, path: str, token: str | None = None, json_body=None) -> tuple[int, dict | list | None]:
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        r = await client().request(method, path, headers=headers, json=json_body)
    except Exception as exc:  # noqa: BLE001
        log.error("API %s %s failed: %s", method, path, exc)
        return 0, None
    try:
        data = r.json()
    except Exception:
        data = None
    return r.status_code, data


# ---------- клавиатуры ----------
def main_kb(role: str = "worker") -> ReplyKeyboardMarkup:
    rows = [[KeyboardButton(text="📋 Мои задачи")]]
    if settings.telegram_webapp_url.startswith("https://"):
        rows.append([KeyboardButton(text="🖥 Открыть панель", web_app=WebAppInfo(url=settings.telegram_webapp_url))])
    if role in MANAGEMENT_ROLES:
        rows.append([KeyboardButton(text="📄 Отчёт (xlsx)")])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def is_boss(chat_id: int) -> bool:
    s = sessions.get(chat_id)
    return bool(s) and s.get("role", "worker") in MANAGEMENT_ROLES


# ---------- /start ----------
@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()  # прерываем любую регистрацию
    parts = (message.text or "").split(maxsplit=1)
    code = parts[1].strip() if len(parts) > 1 else None

    if code and code.startswith("c_"):
        # привязка чата контрагента к карточке (код вида c_XXXX)
        status, data = await api(
            "POST",
            "/api/contractors/bot-link",
            json_body={"code": code[2:], "chat_id": str(message.chat.id)},
        )
        if status == 200 and isinstance(data, dict):
            await message.answer(
                f"Готово! Этот чат привязан к карточке контрагента «{data.get('name', '')}».\n"
                "Теперь ему можно отправлять сообщения из CRM."
            )
        else:
            await message.answer(
                "Код привязки неверный или устарел.\n"
                "Сгенерируйте новый в карточке контрагента: «Подключить Telegram»."
            )
        return

    if code:
        status, data = await api("POST", "/api/auth/bot-link", json_body={"code": code, "chat_id": str(message.chat.id)})
        if status == 200 and isinstance(data, dict):
            sessions[message.chat.id] = {
                "token": data["access_token"],
                "role": data.get("role", "worker"),
                "full_name": data.get("full_name", ""),
            }
            await message.answer(
                f"Готово, {data.get('full_name','')}! Telegram подключён к вашей учётной записи.\n"
                "Теперь уведомления будут приходить и здесь.",
                reply_markup=main_kb(data.get("role", "worker")),
            )
        else:
            await message.answer(
                "Код привязки неверный или устарел.\n"
                "Сгенерируйте новый в панели: 🔔 → «Подключить Telegram»."
            )
        return

    s = sessions.get(message.chat.id)
    if s:
        await message.answer(
            f"Здравствуйте, {s['full_name']}! Вы вошли как {ROLE_RU.get(s['role'], s['role'])}.\n\n"
            "• /tasks — мои задачи\n"
            "• /report — отчёт xlsx (начальник)\n"
            "• /logout — выйти",
            reply_markup=main_kb(s["role"]),
        )
        return

    await message.answer(
        "Здравствуйте! Это Telegram-бот CRM.\n\n"
        "• /login — войти по email и паролю\n"
        "• /register — зарегистрироваться\n"
        "• /start &lt;код&gt; — привязать Telegram к учётной записи "
        "(код берётся в панели: 🔔 → «Подключить Telegram»)\n\n"
        "После входа: /tasks — мои задачи.",
        parse_mode=ParseMode.HTML,
        reply_markup=ReplyKeyboardRemove(),
    )


# ---------- /cancel ----------
@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    cur = await state.get_state()
    await state.clear()
    if cur:
        await message.answer("Действие отменено.")
    else:
        await message.answer("Нечего отменять.")


# ---------- Регистрация ----------
@router.message(Command("register"))
async def cmd_register(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(Reg.full_name)
    await message.answer("Регистрация. Введите ФИО (Фамилия И.О.):\n\n/cancel — отменить")


@router.message(Reg.full_name)
async def reg_fullname(message: Message, state: FSMContext):
    await state.update_data(full_name=(message.text or "").strip())
    await state.set_state(Reg.position)
    await message.answer("Введите должность:")


@router.message(Reg.position)
async def reg_position(message: Message, state: FSMContext):
    await state.update_data(position=(message.text or "").strip())
    await state.set_state(Reg.birth_date)
    await message.answer("Введите дату рождения (ГГГГ-ММ-ДД) или «-», чтобы пропустить:")


@router.message(Reg.birth_date)
async def reg_birth(message: Message, state: FSMContext):
    txt = (message.text or "").strip()
    await state.update_data(birth_date=None if txt in ("", "-") else txt)
    await state.set_state(Reg.email)
    await message.answer("Введите email:")


@router.message(Reg.email)
async def reg_email(message: Message, state: FSMContext):
    await state.update_data(email=(message.text or "").strip())
    await state.set_state(Reg.password)
    await message.answer("Придумайте пароль:")


@router.message(Reg.password)
async def reg_password(message: Message, state: FSMContext):
    data = await state.get_data()
    await state.clear()
    status, resp = await api("POST", "/api/auth/register", json_body={
        "full_name": data.get("full_name"),
        "position": data.get("position", ""),
        "birth_date": data.get("birth_date"),
        "email": data.get("email"),
        "password": (message.text or "").strip(),
    })
    if status == 201:
        await message.answer(
            "Регистрация отправлена. Вход станет доступен после подтверждения руководителем.",
            reply_markup=ReplyKeyboardRemove(),
        )
    else:
        msg = resp.get("detail") if isinstance(resp, dict) else "Ошибка"
        await message.answer(f"Не удалось зарегистрироваться: {msg}")


# ---------- Вход ----------
@router.message(Command("login"))
async def cmd_login(message: Message, state: FSMContext):
    await state.clear()
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 3:
        await message.answer(
            "Вход в аккаунт:\n/login email пароль\n\nПример: /login ivanov@example.ru mypassword"
        )
        return
    email, password = parts[1], parts[2]
    status, resp = await api("POST", "/api/auth/login", json_body={"email": email, "password": password})
    if status == 200 and isinstance(resp, dict):
        user = resp["user"]
        sessions[message.chat.id] = {
            "token": resp["access_token"],
            "role": user.get("role", "worker"),
            "full_name": user.get("full_name", ""),
        }
        await message.answer(
            f"Вход выполнен: {user['full_name']} ({ROLE_RU.get(user.get('role'), '')})",
            reply_markup=main_kb(user.get("role", "worker")),
        )
    else:
        msg = resp.get("detail") if isinstance(resp, dict) else "ошибка"
        await message.answer(f"Не удалось войти: {msg}")


@router.message(Command("logout"))
async def cmd_logout(message: Message):
    sessions.pop(message.chat.id, None)
    await message.answer("Вы вышли из аккаунта.", reply_markup=ReplyKeyboardRemove())


def need_auth(message_or_call) -> str | None:
    s = sessions.get(message_or_call.chat.id)
    return s["token"] if s else None


# ---------- Задачи ----------
@router.message(Command("tasks"))
async def cmd_tasks(message: Message):
    await send_tasks(message)


@router.message(F.text == "📋 Мои задачи")
async def btn_tasks(message: Message):
    await send_tasks(message)


async def send_tasks(message: Message):
    token = need_auth(message)
    if not token:
        await message.answer("Сначала войдите: /login email пароль")
        return
    status, tasks = await api("GET", "/api/tasks?scope=mine", token=token)
    if status != 200 or not isinstance(tasks, list):
        await message.answer("Не удалось получить задачи.")
        return
    if not tasks:
        await message.answer("У вас нет активных задач.")
        return
    kb = InlineKeyboardBuilder()
    for t in tasks:
        mark = (
            "✅" if t["status"] == "done"
            else ("●" if t["status"] == "in_progress" else ("✖" if t["status"] == "cancelled" else "○"))
        )
        kb.button(text=f"{mark} {t['title'][:45]}", callback_data=f"task:{t['id']}")
    kb.adjust(1)
    await message.answer("Ваши задачи:", reply_markup=kb.as_markup())


@router.callback_query(F.data.startswith("task:"))
async def cb_task(call):
    token = need_auth(call.message)
    if not token:
        await call.answer("Сначала войдите", show_alert=True)
        return
    try:
        task_id = int(call.data.split(":")[1])
    except (IndexError, ValueError):
        await call.answer("Некорректная задача")
        return
    status, t = await api("GET", f"/api/tasks/{task_id}", token=token)
    if status != 200 or not isinstance(t, dict):
        await call.answer("Не удалось получить задачу", show_alert=True)
        return
    await call.answer()
    await call.message.answer(describe_task(t))


def describe_task(t: dict) -> str:
    assignees = ", ".join(a["full_name"] for a in t.get("assignees", [])) or "не назначены"
    days = t.get("days_left")
    if days is None:
        dl = "дедлайн не указан"
    elif days < 0:
        dl = f"просрочено на {-days} дн."
    elif days == 0:
        dl = "дедлайн сегодня"
    elif days == 1:
        dl = "остался 1 день"
    else:
        dl = f"осталось {days} дн."
    desc = (t.get("description") or "").strip()
    stages = (t.get("stages") or "").strip()
    deadline = (t.get("deadline") or "—")[:10]
    text = (
        f"<b>{html_escape(t['title'])}</b>\n"
            f"Статус: {STATUS_RU.get(t['status'], t['status'])} · Периодичность: {TAG_RU.get(t['tag'], t['tag'])}\n"
            f"Инициатор: {html_escape(t['creator']['full_name'])}\n"
        f"Ответственные: {html_escape(assignees)}\n"
        f"Дедлайн: {deadline} ({dl})"
    )
    if desc:
        text += f"\n\n{html_escape(desc[:1200])}"
    if stages:
        text += f"\n\n<i>Этапы:</i>\n{html_escape(stages[:800])}"
    return text


def html_escape(s: str) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


# ---------- Отчёт xlsx (начальник/админ) ----------
@router.message(Command("report"))
async def cmd_report(message: Message):
    token = need_auth(message)
    if not token:
        await message.answer("Сначала войдите: /login email пароль")
        return
    if not is_boss(message.chat.id):
        await message.answer("Отчёты доступны только начальнику и админу.")
        return
    parts = (message.text or "").split()
    if len(parts) >= 3:
        # /report 2026-11-01 2026-11-30
        d1, d2 = parts[1], parts[2]
        status, resp = await api("POST", "/api/exports/period", token=token, json_body={"date_from": d1, "date_to": d2})
        if status == 200 and isinstance(resp, dict):
            await _send_export_file(message, token, resp["id"], resp["filename"])
        else:
            await message.answer("Не удалось сделать отчёт. Проверьте даты.")
        return
    kb = InlineKeyboardBuilder()
    kb.button(text="За текущий месяц", callback_data="report:month")
    kb.button(text="За период", callback_data="report:period")
    kb.adjust(2)
    await message.answer("Выберите тип отчёта:", reply_markup=kb.as_markup())


@router.message(F.text == "📄 Отчёт (xlsx)")
async def btn_report(message: Message):
    await cmd_report(message)


@router.callback_query(F.data == "report:month")
async def cb_report_month(call):
    token = need_auth(call.message)
    if not is_boss(call.message.chat.id):
        await call.answer("Нет прав", show_alert=True)
        return
    await call.answer()
    await send_report(call, token, kind="month")


@router.callback_query(F.data == "report:period")
async def cb_report_period(call):
    await call.answer()
    await call.message.answer("Отправьте даты в формате:\n/report 2026-11-01 2026-11-30")


async def send_report(call, token: str | None, kind: str):
    if not token:
        await call.message.answer("Сначала войдите: /login email пароль")
        return
    if kind == "month":
        status, resp = await api("POST", "/api/exports/current-month", token=token)
        if status == 200 and isinstance(resp, dict):
            await _send_export_file(call.message, token, resp["id"], resp["filename"])
        else:
            await call.message.answer("Не удалось сделать отчёт (возможно, нет прав).")


async def _send_export_file(message: Message, token: str, export_id: int, filename: str):
    try:
        r = await client().get(f"/api/exports/{export_id}/download", headers={"Authorization": f"Bearer {token}"})
    except Exception as exc:  # noqa: BLE001
        log.error("download export failed: %s", exc)
        await message.answer("Не удалось скачать отчёт.")
        return
    if r.status_code != 200:
        await message.answer("Не удалось скачать отчёт.")
        return
    await message.answer_document(
        BufferedInputFile(r.content, filename=filename),
        caption="Отчёт готов.",
    )


# ---------- Запуск ----------
async def run_polling():
    if not settings.telegram_bot_token:
        log.error("TELEGRAM_BOT_TOKEN не задан в backend/.env — бот не запущен.")
        return

    proxy_url = (settings.telegram_proxy or "").strip() or None
    default_props = DefaultBotProperties(parse_mode=ParseMode.HTML)

    if proxy_url:
        # aiohttp не умеет socks5 сам по себе; AiohttpSession(proxy=...) использует aiohttp-socks
        log.info("Используется прокси для Telegram: %s", proxy_url)
        session = AiohttpSession(proxy=proxy_url)
        bot = Bot(token=settings.telegram_bot_token, session=session, default=default_props)
    else:
        bot = Bot(token=settings.telegram_bot_token, default=default_props)

    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    try:
        me = await bot.get_me()
        log.info("Telegram-бот запущен (polling): @%s", me.username)
    except TelegramBadRequest as exc:
        log.error("Ошибка обращения к Telegram (проверьте токен): %s", exc)
        await bot.session.close()
        return
    except Exception as exc:  # noqa: BLE001
        log.error("Не удалось связаться с Telegram (проверьте прокси/сеть): %s", exc)
        await bot.session.close()
        return
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()
        if _client:
            await _client.aclose()


if __name__ == "__main__":
    asyncio.run(run_polling())
