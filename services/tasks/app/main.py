"""tasks-svc: MeisterTask como servicio (tools para el bot, API para la web, resumen diario)."""

import logging
from contextlib import asynccontextmanager

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from svc_common import ServiceError, create_service
from svc_common.auth import require_user_id

from . import config, daily, dashboard, linked, permissions, search
from . import settings as st
from .tools import prompt_context, registry

SERVICE_NAME = "tasks"
VERSION = "0.1.0"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


_scheduler: BackgroundScheduler | None = None


def schedule_daily() -> None:
    """(Re)programa el resumen diario con la hora y el estado de Ajustes."""
    if _scheduler is None:
        return
    cfg = st.get()
    if _scheduler.get_job("daily_summary"):
        _scheduler.remove_job("daily_summary")
    if cfg["enabled"]:
        hour, minute = (int(x) for x in cfg["time"].split(":"))
        _scheduler.add_job(daily.run_daily_job, CronTrigger(hour=hour, minute=minute), id="daily_summary",
                           misfire_grace_time=600)
        logger.info("Resumen diario programado a las %s (%s)", cfg["time"], config.TIMEZONE)
    else:
        logger.info("Resumen diario desactivado en Ajustes")


@asynccontextmanager
async def lifespan(_app):
    global _scheduler
    # Sin DAILY_SUMMARY_TIME (desarrollo y tests) no se arranca el planificador.
    if config.DAILY_SUMMARY_TIME:
        _scheduler = BackgroundScheduler(timezone=config.TIMEZONE)
        _scheduler.start()
        schedule_daily()
    yield
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None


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


@api.get("/destinations")
async def get_destinations(user: permissions.UserConfig = Depends(_user)) -> dict:
    """Proyectos y secciones donde se puede crear una tarea."""
    return {"projects": await run_in_threadpool(linked.destinations, user)}


class LinkedIn(BaseModel):
    section_id: int
    name: str = Field(min_length=1, max_length=400)
    notes: str = Field(default="", max_length=4000)
    due: str | None = Field(default=None, max_length=16)        # YYYY-MM-DD, o YYYY-MM-DDTHH:MM en hora local
    checklist: list[str] = Field(default=[], max_length=60)


class LinkedChange(BaseModel):
    task_id: int
    name: str = Field(default="", max_length=400)
    notes: str = Field(default="", max_length=4000)
    due: str | None = Field(default=None, max_length=16)        # null (enviado) = sin fecha
    done: bool = False


# Las usa todos-svc; la web no llega a los POST (no están en ALLOWED_POSTS).
@api.post("/linked-tasks")
async def create_linked(body: LinkedIn, user: permissions.UserConfig = Depends(_user)) -> dict:
    return await run_in_threadpool(lambda: linked.create(user, **body.model_dump()))


@api.post("/linked-tasks/update")
async def update_linked(body: LinkedChange, user: permissions.UserConfig = Depends(_user)) -> dict:
    """Cambia solo los campos enviados."""
    changes = body.model_dump(include=body.model_fields_set - {"task_id"})
    return await run_in_threadpool(linked.update, user, body.task_id, changes)


@api.get("/linked-tasks")
async def linked_states(ids: list[int] = Query(max_length=500), user: permissions.UserConfig = Depends(_user)) -> dict:
    return {"states": await run_in_threadpool(linked.states, user, ids)}


@api.get("/settings")
async def get_settings() -> dict:
    """Hora, estado y bloques del resumen diario (y cuándo llega el próximo)."""
    data = await run_in_threadpool(st.public)
    job = _scheduler.get_job("daily_summary") if _scheduler else None
    data["next_run"] = job.next_run_time.strftime("%Y-%m-%dT%H:%M") if job and job.next_run_time else None
    return data


@api.post("/settings")
async def save_settings(body: dict) -> dict:
    """Cambia la hora, el estado o los bloques; el resumen se reprograma al momento."""
    await run_in_threadpool(st.update, body)
    schedule_daily()
    return await get_settings()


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
