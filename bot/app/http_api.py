"""API HTTP del bot: /notify para los servicios y /api/interactions para la web."""

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from svc_common import ServiceError, create_service

from .core import BotCore


class Notification(BaseModel):
    user_id: str = Field(min_length=1)
    text: str = Field(min_length=1)


def build_app(core: BotCore, lifespan=None):
    notify_router = APIRouter()

    @notify_router.post("/notify")
    async def notify(body: Notification) -> dict:
        # Solo a usuarios registrados: un servicio no puede escribir a cualquiera.
        if not core.is_allowed(body.user_id):
            raise ServiceError("unknown_user", f"El usuario {body.user_id} no está registrado en el bot", 404)
        try:
            await core.notify(body.user_id, body.text)
        except Exception as exc:
            raise ServiceError("telegram_error", f"Telegram rechazó el mensaje: {exc}", 502)
        return {"sent": True}

    api = APIRouter()

    @api.get("/interactions")
    async def interactions(limit: int = Query(50, ge=1, le=500)) -> dict:
        return {"interactions": core.store.recent(limit)}

    app = create_service("bot", "0.1.0", routers=[api], lifespan=lifespan)
    app.include_router(notify_router)
    return app
