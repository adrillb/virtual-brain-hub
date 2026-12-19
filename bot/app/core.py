"""Lógica del bot independiente de Telegram (para poder probarla sin red)."""

import logging
from collections.abc import Awaitable, Callable

from . import agent
from .services import ServiceHub
from .store import InteractionStore
from .users import BotUsers

logger = logging.getLogger(__name__)

TELEGRAM_LIMIT = 4096
NO_ACCESS = "No tienes acceso a este bot."

Sender = Callable[[str, str], Awaitable[None]]   # (chat_id, texto)


def split_message(text: str, limit: int = TELEGRAM_LIMIT) -> list[str]:
    """Trocea respuestas largas por saltos de línea respetando el límite de Telegram."""
    chunks, current = [], ""
    for line in text.splitlines(keepends=True):
        while len(line) > limit:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:limit])
            line = line[limit:]
        if len(current) + len(line) > limit:
            chunks.append(current)
            current = ""
        current += line
    if current or not chunks:
        chunks.append(current)
    return chunks


class BotCore:
    def __init__(self, llm, hub: ServiceHub, users: BotUsers, store: InteractionStore, send: Sender):
        self.llm, self.hub, self.users, self.store, self.send = llm, hub, users, store, send

    def is_allowed(self, user_id: str) -> bool:
        return self.users.get(user_id) is not None

    async def handle_text(self, user_id: str, text: str, kind: str = "text") -> str:
        """Procesa un mensaje y devuelve la respuesta (no la envía)."""
        user = self.users.get(user_id)
        if user is None:
            logger.warning("[Auth] acceso denegado user_id=%s", user_id)
            return NO_ACCESS
        try:
            result = await agent.run(self.llm, self.hub, user_id, text)
        except Exception as exc:
            logger.exception("[Error] user=%s", user_id)
            self.store.log(user_id=user_id, kind=kind, text=text, error=f"{type(exc).__name__}: {exc}")
            return f"⚠️ Ha ocurrido un error:\n{type(exc).__name__}: {exc}"

        self.store.log(user_id=user_id, kind=kind, text=text, reply=result.reply, tool_calls=result.tool_calls,
                       prompt_tokens=result.prompt_tokens, completion_tokens=result.completion_tokens)
        if not user.is_admin:
            await self._notify_admins(user.name, text, result.reply)
        return result.reply

    async def _notify_admins(self, user_name: str, text: str, reply: str) -> None:
        note = f"-- Notificación --\nUsuario: {user_name}\nPregunta: {text}\nRespuesta: {reply}"
        for admin in self.users.admins():
            try:
                await self.notify(admin.telegram_id, note)
            except Exception as exc:
                logger.error("No se pudo notificar al admin %s: %s", admin.telegram_id, exc)

    async def notify(self, user_id: str, text: str) -> None:
        for chunk in split_message(text):
            await self.send(user_id, chunk)
