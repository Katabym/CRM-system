"""Точка входа FastAPI: API + раздача статического фронтенда."""
from __future__ import annotations

import json
import logging
import typing
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles


class UTF8JSONResponse(JSONResponse):
    """JSON с явным charset=utf-8 и без экранирования кириллицы (читаемо и в логах)."""

    media_type = "application/json; charset=utf-8"

    def render(self, content: typing.Any) -> bytes:
        return json.dumps(
            content,
            ensure_ascii=False,
            allow_nan=False,
            indent=None,
            separators=(",", ":"),
            default=str,
        ).encode("utf-8")

from .config import BASE_DIR, settings
from .database import init_db
from .routers import (
    agent_jobs,
    ai,
    auth,
    calendar,
    contractors,
    exports,
    imports,
    messages,
    notifications,
    objects,
    projects,
    stats,
    storage,
    system,
    tasks,
    templates,
    users,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("crm")

FRONTEND_DIR = (BASE_DIR.parent / "frontend").resolve()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if settings.seed_demo:
        from .seed import seed_if_empty

        seed_if_empty()
    # Планировщик включаем всегда (в dev-автоперезагрузке может дублироваться — это ок)
    try:
        from .scheduler import start_scheduler

        start_scheduler()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Планировщик не запущен: %s", exc)
    yield
    try:
        from .scheduler import shutdown_scheduler

        shutdown_scheduler()
    except Exception:  # noqa: BLE001
        pass


app = FastAPI(
    title="CRM системы задач",
    version="1.0.0",
    lifespan=lifespan,
    default_response_class=UTF8JSONResponse,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API-роутеры
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(projects.router)
app.include_router(tasks.router)
app.include_router(notifications.router)
app.include_router(exports.router)
app.include_router(imports.router)
app.include_router(stats.router)
app.include_router(calendar.router)
app.include_router(storage.router)
app.include_router(contractors.router)
app.include_router(objects.router)
app.include_router(templates.router)
app.include_router(messages.router)
app.include_router(ai.router)
app.include_router(agent_jobs.router)
app.include_router(system.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}


# ---- Раздача фронтенда ----
if (FRONTEND_DIR / "css").exists():
    app.mount("/css", StaticFiles(directory=str(FRONTEND_DIR / "css")), name="css")
if (FRONTEND_DIR / "js").exists():
    app.mount("/js", StaticFiles(directory=str(FRONTEND_DIR / "js")), name="js")


@app.get("/")
def index():
    return FileResponse(str(FRONTEND_DIR / "index.html"))


@app.get("/login")
def login_page():
    return FileResponse(str(FRONTEND_DIR / "login.html"))
