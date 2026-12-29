"""archive-svc: lo que se quiere guardar o recordar, en colecciones (restaurantes, pelis, recetas, viajes…).

API en /api para la web. Sin tools para el bot por ahora.
"""

import logging
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from svc_common import create_service
from svc_common.auth import require_user_id

from . import logic as lg

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

SERVICE_NAME = "archive"
VERSION = "0.1.0"


def _user(user_id: str = Depends(require_user_id)) -> str:
    lg.require_user(user_id)
    return user_id


api = APIRouter(dependencies=[Depends(_user)])


class IdIn(BaseModel):
    id: int


class FieldIn(BaseModel):
    id: int | None = None
    name: str = Field(max_length=200)
    kind: str | None = Field(default=None, max_length=10)       # solo al crearlo
    options: list[str] = Field(default=[], max_length=lg.MAX_OPTIONS)


class CollectionIn(BaseModel):
    id: int | None = None
    name: str | None = Field(default=None, max_length=200)
    icon: str | None = Field(default=None, max_length=40)
    todo_label: str | None = Field(default=None, max_length=200)
    done_label: str | None = Field(default=None, max_length=200)
    holds: bool | None = None
    fields_: list[FieldIn] | None = Field(default=None, alias="fields", max_length=lg.MAX_FIELDS)   # la lista completa


class OrderIn(BaseModel):
    ids: list[int] = Field(max_length=lg.MAX_COLLECTIONS)


class EntryIn(BaseModel):
    id: int | None = None
    collection_id: int | None = None
    title: str | None = Field(default=None, max_length=1000)
    note: str | None = Field(default=None, max_length=20_000)
    tags: list[str] | None = Field(default=None, max_length=60)
    done: bool | None = None
    parent_id: int | None = None                                # null (enviado) = sacarla del viaje
    values: dict[str, Any] | None = Field(default=None, max_length=100)     # id del campo -> valor


class VisitIn(BaseModel):
    entry_id: int
    id: int | None = None
    day: str | None = Field(default=None, max_length=10)
    rating: int | None = None
    who: list[str] | None = Field(default=None, max_length=30)
    comment: str | None = Field(default=None, max_length=4000)


class VisitIdIn(BaseModel):
    entry_id: int
    id: int


def _sent(body: BaseModel, *skip: str) -> dict:
    """Solo los campos que han llegado: lo no enviado no se toca."""
    return body.model_dump(include=body.model_fields_set - set(skip))


@api.get("/overview")
async def get_overview() -> dict:
    return await run_in_threadpool(lg.overview)


@api.post("/entries")
async def save_entry(body: EntryIn) -> dict:
    """Crea (sin id) o cambia solo lo enviado."""
    return {"entry": await run_in_threadpool(lambda: lg.save_entry(body.id, **_sent(body, "id")))}


@api.post("/entries/delete")
async def entry_delete(body: IdIn) -> dict:
    await run_in_threadpool(lg.delete_entry, body.id)
    return {"deleted": body.id}


@api.post("/visits")
async def save_visit(body: VisitIn) -> dict:
    return {"entry": await run_in_threadpool(lambda: lg.save_visit(body.entry_id, body.id, **_sent(body, "id", "entry_id")))}


@api.post("/visits/delete")
async def visit_delete(body: VisitIdIn) -> dict:
    return {"entry": await run_in_threadpool(lg.delete_visit, body.entry_id, body.id)}


@api.post("/collections")
async def save_collection(body: CollectionIn) -> dict:
    changes = _sent(body, "id", "fields_")
    if body.fields_ is not None:
        changes["fields"] = [f.model_dump() for f in body.fields_]
    return {"collection": await run_in_threadpool(lambda: lg.save_collection(body.id, **changes))}


@api.post("/collections/order")
async def collections_order(body: OrderIn) -> dict:
    return {"collections": await run_in_threadpool(lg.order_collections, body.ids)}


@api.post("/collections/delete")
async def collection_delete(body: IdIn) -> dict:
    await run_in_threadpool(lg.delete_collection, body.id)
    return {"deleted": body.id}


app = create_service(SERVICE_NAME, VERSION, routers=[api])
