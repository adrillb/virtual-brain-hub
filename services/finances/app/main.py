"""finances-svc: movimientos de gastos e ingresos (app del móvil, web y bot)."""

import logging

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from svc_common import create_service
from svc_common.auth import require_user_id

from . import categories, monefy
from . import finance as fin
from .tools import authorize, prompt_context, registry, visible

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

SERVICE_NAME = "finances"
VERSION = "0.1.0"


def _user(user_id: str = Depends(require_user_id)) -> str:
    fin.require_user(user_id)
    return user_id


api = APIRouter(dependencies=[Depends(_user)])


class TxnIn(BaseModel):
    id: str
    date: str
    type: str
    category: str
    cents: int
    note: str = ""


class UpsertBody(BaseModel):
    transactions: list[TxnIn] = Field(max_length=2000)


class DeleteBody(BaseModel):
    ids: list[str] = Field(max_length=2000)


class ImportBody(BaseModel):
    csv: str = Field(max_length=5_000_000)


@api.get("/categories")
async def get_categories() -> dict:
    return {"categories": [{"id": c, "name": n, "type": k} for c, n, _, k in categories.ALL]}


@api.get("/transactions")
async def get_transactions(date_from: str | None = None, date_to: str | None = None) -> dict:
    """Todos los movimientos (o un rango). La app los guarda en el móvil para funcionar sin conexión."""
    items = await run_in_threadpool(fin.store.list, date_from, date_to)
    return {"transactions": items, "today": fin.today().isoformat()}


@api.post("/transactions")
async def upsert_transactions(body: UpsertBody) -> dict:
    """Crea o actualiza por ID (idempotente: la cola sin conexión puede reenviar sin duplicar)."""
    items = [fin.validate(t.model_dump()) for t in body.transactions]
    saved = await run_in_threadpool(fin.store.upsert, items, "app")
    return {"saved": saved}


@api.post("/transactions/delete")
async def delete_transactions(body: DeleteBody) -> dict:
    deleted = await run_in_threadpool(fin.store.delete, body.ids)
    return {"deleted": deleted}


@api.post("/import/monefy")
async def import_monefy(body: ImportBody) -> dict:
    """Importa un CSV de Monefy sin duplicar lo que ya esté (se puede reimportar)."""
    items = monefy.parse(body.csv)
    imported, skipped = await run_in_threadpool(fin.store.import_dedup, items, "monefy")
    return {"read": len(items), "imported": imported, "skipped": skipped}


@api.get("/summary")
async def get_summary(month: str = Query("", description="YYYY-MM; vacío = mes actual")) -> dict:
    return await run_in_threadpool(fin.summary, month)


app = create_service(
    SERVICE_NAME,
    VERSION,
    registry=registry,
    authorize=authorize,
    visible=visible,
    prompt_context=prompt_context,
    routers=[api],
)
