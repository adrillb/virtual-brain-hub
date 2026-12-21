"""tasks-svc: MeisterTask como servicio (tools para el bot, API para la web, resumen diario)."""

import logging
from contextlib import asynccontextmanager

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import APIRouter, Depends, Query
from starlette.concurrency import run_in_threadpool

from svc_common import ServiceError, create_service
from svc_common.auth import require_user_id

from . import config, daily, dashboard, permissions, search
from .tools import prompt_context, registry

SERVICE_NAME = "tasks"
VERSION = "0.1.0"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app):
    scheduler = None
    if config.DAILY_SUMMARY_TIME:
        hour, minute = (int(x) for x in config.DAILY_SUMMARY_TIME.split(":"))
        scheduler = BackgroundScheduler(timezone=config.TIMEZONE)
        scheduler.add_job(daily.run_daily_job, CronTrigger(hour=hour, minute=minute), id="daily_summary",
                          misfire_grace_time=600)
        scheduler.start()
        logger.info("Resumen diario programado a las %s (%s)", config.DAILY_SUMMARY_TIME, config.TIMEZONE)
    yield
    if scheduler:
        scheduler.shutdown(wait=False)


def _user(user_id: str = Depends(require_user_id)) -> permissions.UserConfig:
    user = permissions.users.get(user_id)
    if user is None:
        raise ServiceError("unknown_user", "Usuario no autorizado", 403)
    return user


api = APIRouter()


@api.get("/daily-summary")
async def get_daily_summary(user: permissions.UserConfig = Depends(_user)) -> dict:
    """Vista previa del resumen de hoy (también sirve al dashboard)."""
    return await run_in_threadpool(daily.build_summary, user)


@api.get("/dashboard")
async def get_dashboard(days: int = Query(7, ge=1, le=60),
                        user: permissions.UserConfig = Depends(_user)) -> dict:
    """Pantalla de tareas de la web: atrasadas, hoy, próximos días y recuento por proyecto."""
    return await run_in_threadpool(dashboard.build_dashboard, user, days)


@api.get("/search-index")
async def get_search_index(include_done: bool = Query(True), refresh: bool = Query(False),
                           user: permissions.UserConfig = Depends(_user)) -> dict:
    """Todas las tareas visibles (abiertas y, si se pide, completadas) para buscar en la web."""
    return await run_in_threadpool(search.search_index, user, include_done, refresh)


@api.post("/daily-summary/send")
async def send_daily_summary(user: permissions.UserConfig = Depends(_user)) -> dict:
    """Envía ahora el resumen por Telegram (sustituye a testing.py)."""
    try:
        summary = await run_in_threadpool(daily.send_summary, user)
    except ServiceError:
        raise
    except Exception as exc:
        raise ServiceError("notify_failed", f"No se pudo enviar por Telegram: {exc}", 502)
    return {"sent": True, "text": summary["text"]}


app = create_service(
    SERVICE_NAME,
    VERSION,
    registry=registry,
    authorize=permissions.authorize,
    visible=permissions.visible,
    prompt_context=prompt_context,
    routers=[api],
    lifespan=lifespan,
)
