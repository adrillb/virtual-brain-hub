"""todos-svc: ToDos con etiqueta temporal y Objetivos (web, bot y resumen diario)."""

import logging

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from svc_common import create_service
from svc_common.auth import require_user_id

from . import logic as lg
from .tools import authorize, prompt_context, registry, visible

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

SERVICE_NAME = "todos"
VERSION = "0.1.0"


def _user(user_id: str = Depends(require_user_id)) -> str:
    lg.require_user(user_id)
    return user_id


api = APIRouter(dependencies=[Depends(_user)])


class TodoIn(BaseModel):
    id: int | None = None
    title: str | None = Field(default=None, max_length=400)
    note: str | None = Field(default=None, max_length=4000)
    horizon: str | None = None
    tags: list[str] | None = Field(default=None, max_length=20)


class DoneIn(BaseModel):
    id: int
    done: bool = True


class IdIn(BaseModel):
    id: int


class MilestoneIn(BaseModel):
    id: int | None = None
    title: str = Field(max_length=400)
    done: bool = False


class GoalIn(BaseModel):
    id: int | None = None
    title: str | None = Field(default=None, max_length=400)
    note: str | None = Field(default=None, max_length=8000)
    target_date: str | None = None
    progress: int | None = None
    milestones: list[MilestoneIn] | None = Field(default=None, max_length=60)


@api.get("/todos")
async def get_todos(done_days: int = Query(default=7, ge=0, le=365)) -> dict:
    """Pendientes y los hechos en los últimos done_days días, con las etiquetas en uso."""
    todos = await run_in_threadpool(lg.list_todos, done_days)
    tags = await run_in_threadpool(lg.store.tags)
    return {"today": lg.today().isoformat(), "horizons": lg.HORIZONS, "todos": todos, "tags": tags}


@api.post("/todos")
async def save_todo(body: TodoIn, user_id: str = Depends(require_user_id)) -> dict:
    """Crea (sin id) o actualiza los campos enviados. Cambiar horizon recalcula la fecha límite.
    Si queda para hoy, el bot lo avisa por Telegram."""
    fields = body.model_dump(exclude={"id"}, exclude_none=True)
    todo = await run_in_threadpool(lambda: lg.save_todo(body.id, **fields, user_id=user_id))
    return {"todo": todo}


@api.post("/todos/done")
async def todo_done(body: DoneIn) -> dict:
    return {"todo": await run_in_threadpool(lg.set_done, body.id, body.done)}


@api.post("/todos/delete")
async def todo_delete(body: IdIn) -> dict:
    await run_in_threadpool(lg.delete_todo, body.id)
    return {"deleted": body.id}


@api.get("/digest")
async def get_digest() -> dict:
    """Bloque de ToDos para el resumen diario de Telegram (atrasados, hoy y próximos 3 días)."""
    return await run_in_threadpool(lg.digest)


@api.get("/goals")
async def get_goals() -> dict:
    return {"goals": await run_in_threadpool(lg.list_goals)}


@api.post("/goals")
async def save_goal(body: GoalIn) -> dict:
    """Crea o actualiza. target_date y progress se envían a null para quitarlos."""
    sent = body.model_fields_set - {"id"}
    kwargs: dict = {k: getattr(body, k) for k in sent if k in ("title", "note", "target_date", "progress")}
    if "milestones" in sent and body.milestones is not None:
        kwargs["milestones"] = [m.model_dump() for m in body.milestones]
    goal = await run_in_threadpool(lambda: lg.save_goal(body.id, **kwargs))
    return {"goal": goal}


@api.post("/goals/done")
async def goal_done(body: DoneIn) -> dict:
    return {"goal": await run_in_threadpool(lg.set_goal_done, body.id, body.done)}


@api.post("/goals/delete")
async def goal_delete(body: IdIn) -> dict:
    await run_in_threadpool(lg.delete_goal, body.id)
    return {"deleted": body.id}


app = create_service(
    SERVICE_NAME,
    VERSION,
    registry=registry,
    authorize=authorize,
    visible=visible,
    prompt_context=prompt_context,
    routers=[api],
)
