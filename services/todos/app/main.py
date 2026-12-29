"""todos-svc: ToDos con etiqueta temporal y Objetivos (web, bot y resumen diario)."""

import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from svc_common import create_service
from svc_common.auth import require_user_id

from . import config
from . import logic as lg
from . import meister
from . import people as pp
from . import reminders as rm
from . import settings as st
from .tools import authorize, prompt_context, registry, visible

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

SERVICE_NAME = "todos"
VERSION = "0.1.0"


def _user(user_id: str = Depends(require_user_id)) -> str:
    lg.require_user(user_id)
    return user_id


api = APIRouter(dependencies=[Depends(_user)])


class ItemIn(BaseModel):
    id: int | None = None
    title: str = Field(max_length=400)
    done: bool = False                  # en un elemento enlazado no cuenta: se marca su ToDo (/todos/done)
    linked_id: int | None = None        # el elemento es ese ToDo; sin enviar = no tocar el enlace


class TodoIn(BaseModel):
    id: int | None = None
    title: str | None = Field(default=None, max_length=400)
    note: str | None = Field(default=None, max_length=4000)
    horizon: str | None = None
    tags: list[str] | None = Field(default=None, max_length=20)
    items: list[ItemIn] | None = Field(default=None, max_length=60)  # lista de control completa
    due_date: str | None = Field(default=None, max_length=10)       # día de 'Fecha concreta'
    remind_time: str | None = Field(default=None, max_length=5)     # 'HH:MM': aviso opcional
    remind_date: str | None = Field(default=None, max_length=10)    # su día (por defecto, la fecha límite)
    remind_off: bool = False                                        # quitar el aviso pendiente
    remind_urgent: bool | None = None                               # ese aviso, urgente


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
    done_total = await run_in_threadpool(lg.store.done_total)
    untagged_done = await run_in_threadpool(lg.store.done_total, True)
    return {"today": lg.today().isoformat(), "horizons": lg.HORIZONS, "todos": todos, "tags": tags,
            "done_total": done_total, "untagged_done": untagged_done}


@api.post("/todos")
async def save_todo(body: TodoIn, user_id: str = Depends(require_user_id)) -> dict:
    """Crea (sin id) o actualiza los campos enviados. Cambiar horizon recalcula la fecha límite."""
    fields = body.model_dump(exclude={"id", "items"}, exclude_none=True)
    items = [it.model_dump(exclude_unset=True) for it in body.items] if body.items is not None else None
    todo = await run_in_threadpool(lambda: rm.save_todo(body.id, **fields, items=items, user_id=user_id))
    return {"todo": todo}


@api.post("/todos/done")
async def todo_done(body: DoneIn) -> dict:
    return {"todo": await run_in_threadpool(rm.set_todo_done, body.id, body.done)}


@api.post("/todos/delete")
async def todo_delete(body: IdIn) -> dict:
    await run_in_threadpool(lg.delete_todo, body.id)
    return {"deleted": body.id}


class MeisterIn(BaseModel):
    id: int
    section_id: int
    # Día, o día y hora local, de la tarea; null (enviado) = sin fecha; sin enviar = lo del ToDo.
    due: str | None = Field(default=None, pattern=r"^\d{4}-\d\d-\d\d(T\d\d:\d\d)?$")


@api.get("/meister")
async def meister_destinations(user_id: str = Depends(require_user_id)) -> dict:
    """Dónde se puede crear la tarea de un ToDo, y la última sección usada."""
    return await run_in_threadpool(meister.destinations, user_id)


@api.post("/todos/meister")
async def meister_create(body: MeisterIn, user_id: str = Depends(require_user_id)) -> dict:
    """Crea en MeisterTask la tarea del ToDo y los deja enlazados."""
    return {"todo": await run_in_threadpool(
        lambda: meister.create(**body.model_dump(exclude_unset=True, exclude={"id"}), todo_id=body.id, user_id=user_id))}


@api.post("/todos/meister/unlink")
async def meister_unlink(body: IdIn) -> dict:
    return {"todo": await run_in_threadpool(meister.unlink, body.id)}


@api.get("/todos/done")
async def get_done(before: str = Query(default="", max_length=40), limit: int = Query(default=50, ge=1, le=200),
                   tag: list[str] = Query(default=[], max_length=50), match: str = Query("any", pattern="^(any|all)$"),
                   untagged: bool = Query(False)) -> dict:
    """ToDos hechos, del más reciente al más antiguo; before = next_before de la página anterior.
    tag (repetible): solo los de alguna de esas etiquetas o, con match=all, los que las tienen todas."""
    return await run_in_threadpool(lg.done_page, before, limit, tag, match == "all", untagged)


@api.get("/search-index")
async def get_search_index() -> dict:
    """ToDos (pendientes y hechos), Objetivos y Avisos, para el buscador de la web."""
    index = await run_in_threadpool(lg.search_index)
    index["reminders"] = await run_in_threadpool(rm.list_reminders)
    return index


class TagIn(BaseModel):
    name: str = Field(max_length=60)
    new_name: str | None = Field(default=None, max_length=60)
    color: str | None = Field(default=None, max_length=7)       # null (enviado) = quitar el color


class TagNameIn(BaseModel):
    name: str = Field(max_length=60)


@api.get("/tags")
async def get_tags() -> dict:
    return {"tags": await run_in_threadpool(lg.store.tags)}


@api.post("/tags")
async def save_tag(body: TagIn) -> dict:
    """Renombrar (a un nombre que ya existe = fusionar) y/o cambiar el color."""
    color = body.color if "color" in body.model_fields_set else ...
    return {"tags": await run_in_threadpool(lambda: lg.update_tag(body.name, body.new_name, color))}


@api.post("/tags/delete")
async def delete_tag(body: TagNameIn) -> dict:
    """Quita la etiqueta de todos sus ToDos."""
    return {"tags": await run_in_threadpool(lg.delete_tag, body.name)}


@api.get("/settings")
async def get_settings() -> dict:
    return await run_in_threadpool(st.public)


@api.post("/settings")
async def save_settings(body: dict) -> dict:
    """Cambia solo las claves enviadas (repaso, urgentes, plazo por defecto)."""
    await run_in_threadpool(st.update, body)
    return await run_in_threadpool(st.public)


@api.get("/digest")
async def get_digest(overdue: bool = Query(True), today: bool = Query(True), tomorrow: bool = Query(True)) -> dict:
    """Bloque de ToDos para el resumen diario de Telegram: atrasados, de hoy y de mañana, cada uno por separado."""
    return await run_in_threadpool(lg.digest, overdue, today, tomorrow)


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


class ReminderIn(BaseModel):
    id: int | None = None
    text: str | None = Field(default=None, max_length=300)
    at: str | None = Field(default=None, max_length=20)        # 'YYYY-MM-DD HH:MM' local
    repeat: str | None = Field(default=None, max_length=20)
    todo_id: int | None = None                                  # null para desligarlo del ToDo
    add_todo: bool = False                                      # crear también un ToDo (solo al crear)
    urgent: bool | None = None                                  # repetir hasta confirmarlo en Telegram


@api.get("/reminders")
async def get_reminders() -> dict:
    return {"reminders": await run_in_threadpool(rm.list_reminders), "repeats": rm.REPEATS}


@api.post("/reminders")
async def save_reminder(body: ReminderIn, user_id: str = Depends(require_user_id)) -> dict:
    """Crea (sin id) o actualiza los campos enviados. todo_id a null lo desliga del ToDo."""
    kwargs: dict = {k: getattr(body, k) for k in ("text", "at", "repeat", "urgent") if getattr(body, k) is not None}
    if "todo_id" in body.model_fields_set:
        kwargs["todo_id"] = body.todo_id
    reminder = await run_in_threadpool(
        lambda: rm.save_reminder(body.id, user_id=user_id, add_todo=body.add_todo, **kwargs))
    return {"reminder": reminder}


@api.post("/reminders/ack")
async def reminder_ack(body: IdIn) -> dict:
    """Confirma un aviso urgente: deja de repetirse."""
    return {"reminder": await run_in_threadpool(rm.ack_reminder, body.id)}


@api.post("/reminders/delete")
async def reminder_delete(body: IdIn) -> dict:
    await run_in_threadpool(rm.delete_reminder, body.id)
    return {"deleted": body.id}


class IdeaIn(BaseModel):
    id: int | None = None
    title: str = Field(max_length=600)
    done: bool = False


class PersonIn(BaseModel):
    id: int | None = None
    name: str | None = Field(default=None, max_length=100)
    birthday: str | None = Field(default=None, max_length=5)    # 'MM-DD'; null = sin cumpleaños
    saint: str | None = Field(default=None, max_length=5)       # 'MM-DD'; null = sin santo
    birth_year: int | None = None
    margin: str | None = Field(default=None, max_length=2)      # 3d, 1w, 2w, 1m; null = sin aviso con margen
    note: str | None = Field(default=None, max_length=4000)
    ideas: list[IdeaIn] | None = Field(default=None, max_length=60)


class ImportEntry(BaseModel):
    ref: str = Field(min_length=1, max_length=60)               # p. ej. 'meistertask:123'
    name: str = Field(max_length=100)
    day: str = Field(max_length=5)
    kinds: list[str] = Field(max_length=2)


class ImportIn(BaseModel):
    people: list[ImportEntry] = Field(max_length=500)


@api.get("/people")
async def get_people() -> dict:
    """Cumpleaños y santos, por la próxima fecha. imported: orígenes ya importados."""
    return {"today": lg.today().isoformat(), "margins": pp.MARGINS, "people": await run_in_threadpool(pp.list_people),
            "imported": sorted(await run_in_threadpool(lg.store.date_refs))}


@api.post("/people")
async def save_person(body: PersonIn) -> dict:
    """Crea (sin id) o cambia solo los campos enviados."""
    changes = body.model_dump(include=body.model_fields_set - {"id"})
    return {"person": await run_in_threadpool(lambda: pp.save_person(body.id, **changes))}


@api.post("/people/delete")
async def person_delete(body: IdIn) -> dict:
    await run_in_threadpool(pp.delete_person, body.id)
    return {"deleted": body.id}


@api.post("/people/import")
async def people_import(body: ImportIn) -> dict:
    return await run_in_threadpool(pp.import_people, [e.model_dump() for e in body.people])


@asynccontextmanager
async def lifespan(_app):
    # Sin BOT_URL (desarrollo y tests) no hay a quién enviar: no se arranca el hilo de avisos.
    scheduler = rm.Scheduler([pp.tick, meister.tick]) if config.BOT_URL else None
    if scheduler:
        scheduler.start()
    yield
    if scheduler:
        scheduler.stop()


app = create_service(
    SERVICE_NAME,
    VERSION,
    registry=registry,
    authorize=authorize,
    visible=visible,
    prompt_context=prompt_context,
    routers=[api],
    lifespan=lifespan,
)
