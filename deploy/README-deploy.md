# Развёртывание CRM на VPS (Ubuntu/Debian)

Краткая пошаговая инструкция. Предполагается домен в зоне **.ru**, например
`crm.example.ru` (замените на свой), и чистый VPS с Ubuntu 22.04/24.04.

Архитектура на сервере:
- FastAPI (uvicorn) слушает `127.0.0.1:8000` — доступен только локально;
- nginx проксирует внешние запросы на `443` → FastAPI и держит HTTPS;
- Telegram-бот работает в режиме polling отдельным сервисом;
- SQLite-база и выгрузки лежат в `/opt/crm/data` (вне кода).

---

## 1. Подготовка сервера

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3 python3-venv python3-pip nginx git certbot python3-certbot-nginx

# отдельный пользователь
sudo useradd -m -s /bin/bash crm
```

## 2. Копирование проекта

Два варианта: `git clone` из репозитория (рекомендуется) или копирование папок по scp.

### 2.1. Через git (репозиторий)

```bash
sudo apt install -y git
sudo mkdir -p /opt/crm && sudo chown crm:crm /opt/crm
sudo -u crm git clone https://github.com/Katabym/CRM-system.git /opt/crm
sudo -u crm mkdir -p /opt/crm/data/storage /opt/crm/data/uploads /opt/crm/data/exports
```

Дальше обновление кода — это `git pull` (см. раздел «Обновление кода»).
`.env` и `data/` в git не входят — их нужно создать/перенести отдельно.

> Если репозиторий приватен, добавьте на сервере deploy key
> (Settings → Deploy keys, только чтение) и используйте
> `git@github.com:Katabym/CRM-system.git`.

### 2.2. Копированием файлов (scp)

```bash
# пример: с вашего компьютера (PowerShell)
scp -r "D:\Users\katab\Desktop\Работа\CRM проект\backend"  crm@ВАШ_IP:/tmp/crm-backend
scp -r "D:\Users\katab\Desktop\Работа\CRM проект\frontend" crm@ВАШ_IP:/tmp/crm-frontend
scp -r "D:\Users\katab\Desktop\Работа\CRM проект\deploy"   crm@ВАШ_IP:/tmp/crm-deploy

# на сервере
sudo mkdir -p /opt/crm
sudo mv /tmp/crm-backend  /opt/crm/backend
sudo mv /tmp/crm-frontend /opt/crm/frontend
sudo mv /tmp/crm-deploy   /opt/crm/deploy
sudo mkdir -p /opt/crm/data/storage
sudo chown -R crm:crm /opt/crm
```

> `.venv`, `data/`, `__pycache__` переносить НЕ нужно — они создаются на сервере.

## 3. Виртуальное окружение и зависимости

```bash
sudo -u crm python3 -m venv /opt/crm/.venv
sudo -u crm /opt/crm/.venv/bin/pip install -U pip
sudo -u crm /opt/crm/.venv/bin/pip install -r /opt/crm/backend/requirements.txt
```

## 4. Настройка `.env`

```bash
sudo -u crm cp /opt/crm/backend/.env.example /opt/crm/backend/.env
sudo -u crm nano /opt/crm/backend/.env
```

Что обязательно поправить:

```
SECRET_KEY=<длинная случайная строка>          # ОБЯЗАТЕЛЬНО заменить
PUBLIC_BASE_URL=https://crm.example.ru
HOST=127.0.0.1
PORT=8000
DATA_DIR=/opt/crm/data                          # абсолютный путь к данным
SEED_DEMO=0                                     # демо-данные на проде не нужны
MAX_UPLOAD_MB=20                                # лимит файла в Хранилище

TELEGRAM_BOT_TOKEN=<ваш токен>
TELEGRAM_WEBAPP_URL=https://crm.example.ru     # ВАЖНО: https, иначе кнопка miniapp не появится
TELEGRAM_PROXY=                                 # socks5://127.0.0.1:10808, если сервер в РФ
```

Необязательные блоки (можно оставить пустыми):

```
# Почта: пока MAIL_MODE=log, письма только пишутся в журнал «Письма» со статусом «В логе»
MAIL_MODE=log
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
SMTP_FROM=CRM <noreply@example.ru>
SMTP_TLS=1
SMTP_SSL=0                           # 1 — для порта 465 (SMTP_SSL), тогда SMTP_TLS=0

# SMS — заготовка (по умолчанию пишет в лог)
SMS_PROVIDER=log
SMS_API_KEY=
SMS_SENDER=
SMS_NOTIFY_EMPLOYEES=0

# ИИ: без этих трёх переменных ИИ выключен и пишет «ИИ не настроен»
LLM_BASE_URL=
LLM_API_KEY=
LLM_MODEL=
LLM_TIMEOUT=60
LLM_PROXY=
LLM_MAX_DOC_CHARS=60000
LLM_MAX_TOKENS=2500          # для reasoning-моделей ставьте с запасом
AGENT_RATE_LIMIT=20
CHAT_ATTACH_MAX_MB=10        # лимит одного вложения в чате «Агент»
CHAT_ATTACH_TOTAL_MB=15      # лимит всех вложений в одном запросе
AGENT_JOB_MAX_RUB=20         # ориентир стоимости одного запуска задания агента
AGENT_DAILY_LIMIT_RUB=100    # максимум расходов на задания агента в день
AGENT_REPORT_MAX_CHARS=60000 # обрезка текста отчёта до сохранения
```

Сгенерировать `SECRET_KEY`:
```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

Права на `.env`:
```bash
sudo chown crm:crm /opt/crm/backend/.env
sudo chmod 600 /opt/crm/backend/.env
```

> Включить реальную отправку почты: заполнить `SMTP_*` и поставить `MAIL_MODE=smtp`,
> затем `sudo systemctl restart crm-api`. Для Rambler (порт 465): `SMTP_PORT=465`,
> `SMTP_SSL=1`, `SMTP_TLS=0`, `SMTP_FROM=CRM <тот же адрес>`.
> Проверить можно в «Администрирование» → «Отправить тестовое письмо» (эндпоинт
> `POST /api/system/test-email`), либо отправив рассылку из задачи и посмотрев журнал
> «Письма» (статус должен стать «Отправлено»).

## 5. Первый запуск и создание администратора

Первый запуск создаст БД и таблицы. Поскольку `SEED_DEMO=0`, пользователей не будет —
администратора нужно создать один раз вручную (пока `SEED_DEMO=0`):

```bash
cd /opt/crm/backend
sudo -u crm /opt/crm/.venv/bin/python - <<'PY'
from app.database import init_db, SessionLocal
from app.models import User, Role, UserStatus
from app.auth import hash_password
from sqlalchemy import select
init_db()
db = SessionLocal()
if not db.scalar(select(User).where(User.email == "admin@example.ru")):
    db.add(User(full_name="Администратор", position="Админ",
                email="admin@example.ru", password_hash=hash_password("СМЕНИТЕ_ПАРОЛЬ"),
                role=Role.admin, status=UserStatus.active))
    db.commit()
    print("admin создан: admin@example.ru")
else:
    print("admin уже есть")
PY
```

Либо, для быстрого старта тестом, можно временно поставить `SEED_DEMO=1` (затем вернуть `0`).

## 6. systemd-сервисы (автозапуск)

Файлы сервисов лежат в `deploy/` проекта. Скопируйте их на сервер (вместе с проектом
или отдельно), затем установите:

```bash
# предполагается, что папка deploy/ скопирована в /opt/crm/deploy
sudo cp /opt/crm/deploy/crm-api.service /etc/systemd/system/
sudo cp /opt/crm/deploy/crm-bot.service /etc/systemd/system/

sudo systemctl daemon-reload
sudo systemctl enable --now crm-api crm-bot
sudo systemctl status crm-api --no-pager
sudo systemctl status crm-bot --no-pager
```
> Если папки `deploy/` на сервере нет — скопируйте её аналогично (scp) или создайте файлы
> вручную из содержимого `deploy/crm-api.service` и `deploy/crm-bot.service`.

Проверить API локально:
```bash
curl http://127.0.0.1:8000/api/health     # => {"status":"ok"}
```

Логи:
```bash
sudo journalctl -u crm-api -f
sudo journalctl -u crm-bot -f
```

## 7. nginx + HTTPS (домен .ru)

Сначала направьте A-запись домена `crm.example.ru` на IP сервера.

```bash
sudo cp /opt/crm/deploy/nginx.conf.example /etc/nginx/sites-available/crm.conf
sudo nano /etc/nginx/sites-available/crm.conf   # заменить crm.example.ru на ваш домен
sudo ln -s /etc/nginx/sites-available/crm.conf /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx

# SSL-сертификат Let's Encrypt (бесплатно, автопродление)
sudo certbot --nginx -d crm.example.ru
```

После этого сайт доступен по `https://crm.example.ru`.
Автопродление сертификата certbot настраивает сам (systemd timer `certbot.timer`).

## 8. Telegram-бот

- Бот работает вторым сервисом `crm-bot` в режиме **polling** (публичный вебхук не нужен).
- В `backend/.env` задан `TELEGRAM_BOT_TOKEN`. После смены токена:
  ```bash
  sudo systemctl restart crm-bot
  ```
- Кнопка «Открыть панель» (WebApp) в боте появится, только если
  `TELEGRAM_WEBAPP_URL=https://...` (то есть после шага 7).
- Чтобы Telegram-уведомления приходили пользователю, он должен привязать аккаунт:
  панель → 🔔 → «Подключить Telegram» → отправить боту `/start <код>`.

---

## Обновление кода после изменений

**Перед обновлением — бэкап** (подробнее в разделе «Резервное копирование»):
```bash
sudo systemctl stop crm-api crm-bot
sudo sqlite3 /opt/crm/data/crm.db ".backup '/root/crm-before-update-$(date +%F).db'"
sudo systemctl start crm-api crm-bot
```

Дальше:

```bash
cd /opt/crm
sudo -u crm git pull                 # или заново скопировать файлы по scp

# если менялись зависимости
sudo -u crm /opt/crm/.venv/bin/pip install -r /opt/crm/backend/requirements.txt

sudo systemctl restart crm-api crm-bot
```

Что происходит при старте:
- **схема БД обновляется автоматически** (`backend/app/migrations.py`), повторный
  запуск ничего не дублирует;
- перед миграциями создаётся копия `crm.db.bak-ГГГГММДД-ЧЧММСС` в каталоге данных;
- в логе видно `Схема БД обновлена до версии N`:
  ```bash
  sudo journalctl -u crm-api -n 50 --no-pager
  ```

Если менялись файлы в `deploy/*.service` или `deploy/nginx.conf.example`:
```bash
sudo cp /opt/crm/deploy/crm-api.service /opt/crm/deploy/crm-bot.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl restart crm-api crm-bot
# для nginx: сравнить с /etc/nginx/sites-available/crm.conf и перезагрузить
sudo nginx -t && sudo systemctl reload nginx
```

Откат:
```bash
sudo systemctl stop crm-api crm-bot
sudo cp /root/crm-before-update-ДАТА.db /opt/crm/data/crm.db
cd /opt/crm && sudo -u crm git checkout <предыдущий-коммит>
sudo systemctl start crm-api crm-bot
```

## Резервное копирование

Вся БД и файлы — в `/opt/crm/data` (`crm.db`, `crm.db-wal`, `crm.db-shm`,
`storage/`, `uploads/`, `exports/`).

SQLite работает в режиме **WAL**, поэтому копировать один `crm.db` недостаточно —
незакоммиченные данные лежат в `crm.db-wal`. Правильно так:

```bash
sudo systemctl stop crm-api crm-bot
sudo mkdir -p /backup/crm-$(date +%F)
sudo cp -a /opt/crm/data/. /backup/crm-$(date +%F)/
sudo systemctl start crm-api crm-bot
```

Либо без остановки — через встроенный бэкап SQLite (безопасно для WAL):
```bash
sudo sqlite3 /opt/crm/data/crm.db ".backup '/backup/crm-$(date +%F).db'"
sudo rsync -a /opt/crm/data/storage/ /backup/storage-$(date +%F)/
```

Хранилище документов (`data/storage/`) растёт и в git не входит — его нужно
копировать отдельно, иначе документы потеряются.

## Где что лежит

| Что | Путь |
|---|---|
| Код | `/opt/crm/backend`, `/opt/crm/frontend` |
| БД и файлы | `/opt/crm/data` (`crm.db`, `crm.db-wal`, `crm.db-shm`) |
| Документы Хранилища | `/opt/crm/data/storage/ГГГГ/ММ/` |
| Старые вложения (до миграции) | `/opt/crm/data/uploads/` |
| Выгрузки xlsx | `/opt/crm/data/exports/` |
| Настройки | `/opt/crm/backend/.env` |
| Сервисы | `/etc/systemd/system/crm-{api,bot}.service` |
| nginx | `/etc/nginx/sites-available/crm.conf` |
| Сертификат | `/etc/letsencrypt/live/<домен>/` |
