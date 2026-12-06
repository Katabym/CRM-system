# CRM — система учёта и контроля задач

Веб-панель + Telegram-бот для постановки задач, контроля дедлайнов и отчётности.
Светлая тёплая тема с зелёными акцентами.

- **Backend:** FastAPI + SQLite (SQLAlchemy)
- **Frontend:** одна HTML-страница (Vanilla JS + CSS, без сборки)
- **Bot:** aiogram 3 (polling)

## Быстрый старт на Windows (локально)

1. Установить зависимости (если ещё нет виртуального окружения):
   ```powershell
   cd 'D:\Users\katab\Desktop\Работа\CRM проект'
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
   ```

2. Создать `backend\.env` (скопировать из `.env.example` и при необходимости поправить):
   ```powershell
   Copy-Item backend\.env.example backend\.env
   ```

3. Запустить API-сервер:
   ```powershell
   cd backend
   ..\.venv\Scripts\python.exe run.py
   ```
   Панель: **http://127.0.0.1:8000** · Swagger: **http://127.0.0.1:8000/docs**

4. (Опционально) запустить Telegram-бота (нужен `TELEGRAM_BOT_TOKEN` в `.env`):
   ```powershell
   cd backend
   ..\.venv\Scripts\python.exe -m bot.bot
   ```

### Демо-аккаунты

Создаются при первом запуске, если в `.env` стоит `SEED_DEMO=1`.

| Роль | Email | Пароль |
|---|---|---|
| Админ | `admin@crm-demo.ru` | `admin` |
| Начальник | `boss@crm-demo.ru` | `boss` |
| Работник | `worker@crm-demo.ru` | `worker` |
| Работник | `sidorova@crm-demo.ru` | `worker` |

Проекты: «Общие», «Проект_1», «Проект_2». Есть заявка на регистрацию и сотрудник в резерве.

## Роли и возможности

- **Работник:** вкладки «Задачи», «Завершённые», «Проекты»; видит задачи, где он автор/ответственный;
  создаёт задачи; редактирует статус/тег/ответственных у своих задач; комментирует и прикрепляет файлы.
- **Начальник:** всё выше + вкладки «Сотрудники», «Выгрузка», «Статистика»; создаёт проекты,
  подтверждает регистрации, отправляет в резерв, правит/удаляет любые задачи, меняет дедлайн, пишет комментарии где угодно.
- **Админ:** всё выше + «Администрирование»: создание сотрудника с автоподтверждением,
  импорт/экспорт xlsx, назначение ролей.

## Telegram-бот

Команды: `/start`, `/login email пароль`, `/register`, `/cancel`, `/tasks`, `/report`
(только начальник/админ), `/logout`. Привязка Telegram к аккаунту:
панель → 🔔 → «Подключить Telegram» → отправить боту `/start <код>`.
Кнопка «Открыть панель» (WebApp) появляется только при `TELEGRAM_WEBAPP_URL=https://...`.

## Структура проекта

```
backend/
  app/            # FastAPI: main, config, models, schemas, auth, routers/*, services/*, scheduler, seed, timeutil
  bot/bot.py      # Telegram-бот (aiogram)
  run.py          # запуск API (uvicorn)
  requirements.txt
  .env.example
frontend/
  index.html      # панель
  login.html      # вход/регистрация
  css/styles.css
  js/*.js         # api, app, tasks, taskModal, employees, exports, stats, notifications
deploy/           # материалы для VPS: nginx, systemd, инструкция
data/             # БД и файлы (создаётся автоматически; на проде — отдельный путь DATA_DIR)
```

## Настройки (backend/.env)

Ключевые переменные:

| Переменная | Назначение |
|---|---|
| `SECRET_KEY` | подпись JWT — **обязательно заменить на проде** |
| `PUBLIC_BASE_URL` | публичный адрес панели |
| `DATA_DIR` | путь к БД и файлам (можно абсолютный) |
| `SEED_DEMO` | `1` — создать демо-данные при первом запуске |
| `MAIL_MODE` / SMTP-* | отправка email (`log` — в лог; `smtp` — реально) |
| `TELEGRAM_BOT_TOKEN` | токен бота от @BotFather |
| `TELEGRAM_WEBAPP_URL` | https-адрес панели для miniapp (в боте) |

## Деплой на VPS (домен .ru, HTTPS)

Подробная пошаговая инструкция: **[deploy/README-deploy.md](deploy/README-deploy.md)** —
nginx + Let's Encrypt (SSL), systemd-сервисы для API и бота, где хранится БД, резервное копирование.

## Примечания

- Время создания задач и расчёт дедлайнов — по Москве (МСК).
- Уведомления о приближении дедлайна начинаются за 2 дня, затем ежедневно и после просрочки;
  дублируются в панель, на email и в Telegram (если аккаунт привязан).
- Дедлайн подсвечивается: оранжевым — если осталось ≤ 2 дней, красным — если просрочен.
