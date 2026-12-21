"""API HTTP del bot: /notify para los servicios y /api/interactions para la web."""

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from svc_common import ServiceError, create_service

from . import config
from .core import BotCore, Button


class ButtonIn(BaseModel):
    text: str = Field(min_length=1, max_length=40)
    tool: str = Field(min_length=3, max_length=100)   # servicio__tool
    args: dict = Field(default_factory=dict)
    done_text: str | None = Field(default=None, max_length=150)


class Notification(BaseModel):
    user_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    buttons: list[ButtonIn] = Field(default_factory=list, max_length=4)


def build_app(core: BotCore, lifespan=None):
    notify_router = APIRouter()

    @notify_router.post("/notify")
    async def notify(body: Notification) -> dict:
        # Solo a usuarios registrados: un servicio no puede escribir a cualquiera.
        if not core.is_allowed(body.user_id):
            raise ServiceError("unknown_user", f"El usuario {body.user_id} no está registrado en el bot", 404)
        try:
            await core.notify(body.user_id, body.text, [Button(**b.model_dump()) for b in body.buttons] or None)
        except Exception as exc:
            raise ServiceError("telegram_error", f"Telegram rechazó el mensaje: {exc}", 502)
        return {"sent": True}

    api = APIRouter()

    @api.get("/interactions")
    async def interactions(limit: int = Query(50, ge=1, le=500)) -> dict:
        return {"interactions": core.store.recent(limit)}

    @api.get("/activity")
    async def activity(days: int = Query(30, ge=1, le=365)) -> dict:
        names = {uid: u.name for uid, u in core.users.all().items()}
        return core.store.activity(days=days, tz_name=config.TIMEZONE, names=names,
                                   price_in=config.PRICE_INPUT_EUR_PER_1M,
                                   price_out=config.PRICE_OUTPUT_EUR_PER_1M)

    app = create_service("bot", "0.1.0", routers=[api], lifespan=lifespan)
    app.include_router(notify_router)
    return app
