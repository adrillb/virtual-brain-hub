"""API HTTP del bot: /notify para los servicios, /backup/* para backups-svc y /api/* para la web."""

import base64
import binascii

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from svc_common import ServiceError, create_service

from . import config
from .core import BotCore, Button
from .openai_usage import OpenAIUsage


class OptionIn(BaseModel):
    text: str = Field(min_length=1, max_length=40)
    tool: str = Field(min_length=3, max_length=100)   # servicio__tool
    args: dict = Field(default_factory=dict)
    done_text: str | None = Field(default=None, max_length=150)

    def button(self) -> Button:
        return Button(**self.model_dump())


class MenuIn(BaseModel):
    """Botón que abre otros en el mismo mensaje."""
    text: str = Field(min_length=1, max_length=40)
    options: list[OptionIn] = Field(min_length=1, max_length=8)

    def button(self) -> Button:
        return Button(text=self.text, options=[o.button() for o in self.options])


class Notification(BaseModel):
    user_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    buttons: list[OptionIn | MenuIn] = Field(default_factory=list, max_length=8)
    group: str | None = Field(default=None, min_length=1, max_length=80)   # repeticiones de un mismo aviso


class Tidy(BaseModel):
    user_id: str = Field(min_length=1)
    group: str = Field(min_length=1, max_length=80)


class BackupFile(BaseModel):
    filename: str = Field(pattern=r"^[\w.\-]{1,100}$")
    content_b64: str = Field(min_length=1)
    caption: str = Field(default="", max_length=1000)


class BackupDelete(BaseModel):
    message_id: int


def build_app(core: BotCore, lifespan=None, openai_usage: OpenAIUsage | None = None):
    usage = openai_usage or OpenAIUsage()
    notify_router = APIRouter()

    @notify_router.post("/notify")
    async def notify(body: Notification) -> dict:
        # Solo a usuarios registrados: un servicio no puede escribir a cualquiera.
        if not core.is_allowed(body.user_id):
            raise ServiceError("unknown_user", f"El usuario {body.user_id} no está registrado en el bot", 404)
        try:
            await core.notify(body.user_id, body.text, [b.button() for b in body.buttons] or None,
                              body.group)
        except Exception as exc:
            raise ServiceError("telegram_error", f"Telegram rechazó el mensaje: {exc}", 502)
        return {"sent": True}

    @notify_router.post("/notify/tidy")
    async def notify_tidy(body: Tidy) -> dict:
        """Aviso completado: borra sus repeticiones y deja solo el último mensaje."""
        return {"deleted": await core.tidy(body.user_id, body.group)}

    def _channel():
        if core.channel is None:
            raise ServiceError("no_backup_channel", "El bot no tiene canal de copias (BOT_BACKUP_CHAT_ID)", 503)
        return core.channel

    @notify_router.post("/backup/send")
    async def backup_send(body: BackupFile) -> dict:
        """Sube un fichero al canal de copias. Solo a ese canal: el chat no se elige desde fuera."""
        channel = _channel()
        try:
            data = base64.b64decode(body.content_b64, validate=True)
        except (binascii.Error, ValueError):
            raise ServiceError("bad_file", "content_b64 no es base64", 422)
        if len(data) > 49 * 1024 * 1024:
            raise ServiceError("too_big", "Telegram no acepta ficheros de más de 50 MB", 413)
        try:
            message_id = await channel.send_document(body.filename, data, body.caption)
        except Exception as exc:
            raise ServiceError("telegram_error", f"Telegram rechazó el fichero: {exc}", 502)
        return {"message_id": message_id}

    @notify_router.post("/backup/delete")
    async def backup_delete(body: BackupDelete) -> dict:
        """Borra un mensaje del canal de copias (Telegram solo deja si tiene menos de 48 h)."""
        try:
            await _channel().delete(body.message_id)
        except ServiceError:
            raise
        except Exception as exc:
            return {"deleted": False, "error": str(exc)}
        return {"deleted": True}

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

    @api.get("/openai-usage")
    async def get_openai_usage(days: int = Query(30, ge=1, le=180)) -> dict:
        """Consumo y coste reales según OpenAI; {"configured": false} si no hay clave de administración."""
        return await usage.get(days)

    app = create_service("bot", "0.1.0", routers=[api], lifespan=lifespan)
    app.include_router(notify_router)
    return app
