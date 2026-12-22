"""backups-svc: copias de seguridad cifradas de lo que solo vive en la Pi (ver backup.py y service.py).

API (con el token interno, a través del gateway para la web):
  GET  /api/status     ajustes, última copia, próxima, copias en la Pi y cuántas hay en el canal
  POST /api/settings   {"time": "HH:MM", "channel": bool}
  POST /api/run        {"channel": bool}: hace una copia ahora
  GET  /api/sd-image   estado de la imagen completa de la SD
  POST /api/sd-image   pide una imagen nueva (la prepara vbh-sdimage.service, ver sdimage.py)
"""

import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from svc_common import create_service

from . import sdimage, service

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)

api = APIRouter()


class RunBody(BaseModel):
    channel: bool = False


@api.get("/status")
async def get_status() -> dict:
    return await run_in_threadpool(service.status)


@api.post("/settings")
async def save_settings(body: dict) -> dict:
    await run_in_threadpool(service.update_settings, body)
    return await get_status()


@api.post("/run")
async def run_now(body: RunBody) -> dict:
    record = await run_in_threadpool(service.run, "manual", body.channel)
    return {"record": record, "status": await get_status()}


@api.get("/sd-image")
async def get_sd_image() -> dict:
    return await run_in_threadpool(sdimage.status)


@api.post("/sd-image")
async def request_sd_image() -> dict:
    return await run_in_threadpool(sdimage.request)


@asynccontextmanager
async def lifespan(_app):
    scheduler = service.Scheduler()
    scheduler.start()
    yield
    scheduler.stop()


app = create_service("backups", "0.1.0", routers=[api], lifespan=lifespan)
