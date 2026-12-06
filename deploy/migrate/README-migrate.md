# Переезд CRM на новый VPS (Германия)

Старый сервер: `195.208.119.135`
Новый сервер:  `179.253.66.51`
Домен: `testn8n.ru` (тот же)
Ubuntu, доступ root по SSH.
**VPN / Xray НЕ ставим** — в Германии Telegram доступен напрямую.

---

## Что из файлов этой папки куда кладётся

| Файл из `deploy/migrate/` | Куда на новом сервере |
|---|---|
| `env.new-server` | `/opt/crm/backend/.env` |
| `nginx-testn8n.conf` | `/etc/nginx/sites-available/testn8n.ru` |
| `crm-api.service` | `/etc/systemd/system/crm-api.service` |
| `crm-bot.service` | `/etc/systemd/system/crm-bot.service` |

> Папки `backend/`, `frontend/` берёте с Windows (актуальная версия) или со старого сервера.
> `.venv` НЕ переносите — создаётся заново.

---

## ШАГ 1. На СТАРОМ сервере — забрать данные

```bash
# на старом сервере (195.208.119.135)
systemctl stop crm-api crm-bot
mkdir -p /root/crm-export
cp -r /opt/crm/data /root/crm-export/data
cp /opt/crm/backend/.env /root/crm-export/backend.env
tar czf /root/crm-export.tar.gz -C /root crm-export
ls -lh /root/crm-export.tar.gz
systemctl start crm-api crm-bot
```

Забрать на компьютер:
```powershell
scp root@195.208.119.135:/root/crm-export.tar.gz .
```

**Сразу узнайте старый SECRET_KEY** (нужен для нового `.env`):
```bash
grep '^SECRET_KEY=' /root/crm-export/backend.env
```

---

## ШАГ 2. На НОВОМ сервере — базовая система

```bash
# на новом сервере (179.253.66.51), root
apt update && apt upgrade -y
apt install -y python3 python3-venv python3-pip nginx certbot python3-certbot-nginx

useradd --system --create-home --shell /usr/sbin/nologin crm || true
mkdir -p /opt/crm
```

---

## ШАГ 3. На НОВОМ сервере — положить проект

С Windows (PowerShell):
```powershell
scp -r "D:\Users\katab\Desktop\Работа\CRM проект\backend"  root@179.253.66.51:/opt/crm/
scp -r "D:\Users\katab\Desktop\Работа\CRM проект\frontend" root@179.253.66.51:/opt/crm/
scp -r "D:\Users\katab\Desktop\Работа\CRM проект\deploy"   root@179.253.66.51:/opt/crm/
```

Проверка на сервере:
```bash
ls /opt/crm           # => backend  frontend  deploy
```

---

## ШАГ 4. На НОВОМ сервере — данные и .env

Восстановить данные:
```bash
mkdir -p /opt/crm/data
tar xzf /root/crm-export.tar.gz -C /tmp
cp -r /tmp/crm-export/data/. /opt/crm/data/
```

Положить `.env`:
```bash
cp /opt/crm/deploy/migrate/env.new-server /opt/crm/backend/.env
nano /opt/crm/backend/.env
```

**Обязательно вписать в `.env`:**
- `SECRET_KEY=` — **тот же**, что на старом сервере (с шага 1).
- `TELEGRAM_BOT_TOKEN=` — тот же токен.
- `TELEGRAM_PROXY=` — **оставить пустым**.
- `DATA_DIR=/opt/crm/data` — уже так.

Права:
```bash
chown -R crm:crm /opt/crm
chmod 600 /opt/crm/backend/.env
chmod -R u+rwX /opt/crm/data
```

---

## ШАГ 5. На НОВОМ сервере — venv и зависимости

```bash
python3 -m venv /opt/crm/.venv
/opt/crm/.venv/bin/python -m pip install --upgrade pip
/opt/crm/.venv/bin/python -m pip install -r /opt/crm/backend/requirements.txt
```

Проверка:
```bash
/opt/crm/.venv/bin/python -c "import fastapi, uvicorn, sqlalchemy, pydantic, jose, openpyxl, apscheduler, aiogram, httpx; print('OK')"
```

> `aiohttp-socks` не нужен — прокси не используем. Код бота совместим: при пустом
> `TELEGRAM_PROXY` работает напрямую.

---

## ШАГ 6. На НОВОМ сервере — первый запуск и проверка по IP

```bash
systemctl daemon-reload
systemctl enable crm-api crm-bot
systemctl start crm-api
sleep 3
curl http://127.0.0.1:8000/api/health
```
Должно быть `{"status":"ok"}`.

Проверить, что база старого сервера подхватилась (логин):
```bash
curl -s -X POST http://127.0.0.1:8000/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"ubeigyqbna@rambler.ru","password":"ВАШ_ПАРОЛЬ"}'
```
Должен вернуться `access_token`.

Бота пока не стартуем.

---

## ШАГ 7. На НОВОМ сервере — nginx по HTTP

```bash
cp /opt/crm/deploy/migrate/nginx-testn8n.conf /etc/nginx/sites-available/testn8n.ru
ln -sf /etc/nginx/sites-available/testn8n.ru /etc/nginx/sites-enabled/testn8n.ru
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx
```

Проверка по IP (DNS ещё на старом сервере):
```bash
curl -s -o /dev/null -w "%{http_code}\n" -H "Host: testn8n.ru" http://179.253.66.51/
```
Должно быть `200`.

---

## ШАГ 8. ПЕРЕКЛЮЧИТЬ DNS (вы, в панели reg.ru)

Только после успешной проверки по IP:

- **reg.ru** → домен `testn8n.ru` → DNS-зона:
  - `A` `@` → **179.253.66.51**
  - `A` `www` → **179.253.66.51** (если нужен www)

Проверка:
```bash
dig +short testn8n.ru @8.8.8.8
dig +short testn8n.ru @ns1.reg.ru
```
Оба должны вернуть `179.253.66.51`.

---

## ШАГ 9. На НОВОМ сервере — SSL и бот

После того как DNS указывает на новый сервер:
```bash
certbot --nginx -d testn8n.ru -d www.testn8n.ru -m ubeigyqbna@rambler.ru --agree-tos --redirect
```

Проверка:
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://testn8n.ru
```
=> `200`.

Запуск бота (напрямую, без прокси):
```bash
systemctl enable --now crm-bot
sleep 8
journalctl -u crm-bot -n 15 --no-pager
```
В логе: `Telegram-бот запущен (polling): @crm_uved_bot`.
В Telegram `/start` — должен ответить.

---

## ШАГ 10. Прочее

**Автопродление SSL:**
```bash
systemctl status certbot.timer --no-pager
certbot renew --dry-run
```

**Бэкап базы** (нужен `sqlite3`):
```bash
apt install -y sqlite3 && mkdir -p /root/backups
crontab -e
# добавить строку:
0 3 * * * sqlite3 /opt/crm/data/crm.db ".backup /root/backups/crm-$(date +\%F).db"
```

**Старый сервер** — после суток работы нового можно выключать.

---

## Чек-лист

- [ ] `backend/`, `frontend/`, `deploy/` скопированы в `/opt/crm`
- [ ] папка `data` (crm.db + uploads/exports) перенесена в `/opt/crm/data`
- [ ] создан `/opt/crm/backend/.env`, вписаны тот же `SECRET_KEY` и токен, `TELEGRAM_PROXY` пуст
- [ ] venv + зависимости установлены, проверка импортов `OK`
- [ ] `curl http://127.0.0.1:8000/api/health` → ok
- [ ] логин с базой старого сервера работает
- [ ] nginx поднят, `curl -H "Host: testn8n.ru" http://179.253.66.51/` → 200
- [ ] **DNS переставлен на 179.253.66.51** и применился
- [ ] `certbot --nginx -d testn8n.ru -d www.testn8n.ru` → сертификат выпущен
- [ ] `https://testn8n.ru` → 200
- [ ] `crm-bot` запущен, в логе `@crm_uved_bot`, `/start` отвечает
- [ ] бэкап базы настроен
