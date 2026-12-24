"""Lógica del bot independiente de Telegram (para poder probarla sin red)."""

import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from . import agent
from .services import ServiceHub
from .store import InteractionStore
from .users import BotUsers

logger = logging.getLogger(__name__)

TELEGRAM_LIMIT = 4096
NO_ACCESS = "No tienes acceso a este bot."

# (chat_id, texto, botones): botones = [(texto, callback_data)] o None
Sender = Callable[..., Awaitable[None]]

ACTION_PREFIX = "a:"


@dataclass
class Button:
    """Botón de un aviso: al pulsarlo, el bot ejecuta `tool` (servicio__tool) como el usuario."""

    text: str
    tool: str
    args: dict
    done_text: str | None = None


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
    def __init__(self, llm, hub: ServiceHub, users: BotUsers, store: InteractionStore, send: Sender, channel=None):
        self.llm, self.hub, self.users, self.store, self.send = llm, hub, users, store, send
        # Canal privado de copias de seguridad: objeto con send_document(...) y delete(...), o None.
        self.channel = channel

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

    async def notify(self, user_id: str, text: str, buttons: list[Button] | None = None) -> None:
        chunks = split_message(text)
        keyboard = None
        if buttons:
            keyboard = [(b.text, ACTION_PREFIX + self.store.save_action(
                user_id=user_id, tool=b.tool, args=b.args, label=b.text, done_text=b.done_text)) for b in buttons]
        for i, chunk in enumerate(chunks):
            if keyboard and i == len(chunks) - 1:
                await self.send(user_id, chunk, keyboard)   # los botones van en el último trozo
            else:
                await self.send(user_id, chunk)

    def same_tool(self, data: str, pressed: str) -> bool:
        """Si otro botón del mensaje, sin usar, hace lo mismo que el pulsado pero con otra cosa."""
        if data == pressed:
            return False
        a, b = (self.store.get_action(d.removeprefix(ACTION_PREFIX)) for d in (data, pressed))
        return bool(a and b and a["tool"] == b["tool"] and not a["used_at"])

    async def run_action(self, user_id: str, data: str) -> tuple[bool, str]:
        """Ejecuta el botón pulsado. Devuelve (hecho, texto corto para Telegram)."""
        action = self.store.get_action(data.removeprefix(ACTION_PREFIX))
        if action is None:
            return False, "Este botón ya no es válido."
        if action["user_id"] != user_id or not self.is_allowed(user_id):
            logger.warning("[Botón] user=%s intentó usar un botón de %s", user_id, action["user_id"])
            return False, "Este botón no es tuyo."
        if action["used_at"]:
            return False, "Ya estaba hecho."
        # Pasa por el servicio como cualquier tool: mismos permisos que un mensaje normal.
        raw = await self.hub.call_tool(action["tool"], action["args"], user_id)
        try:
            result = json.loads(raw)
        except ValueError:
            result = None
        error = result.get("error") if isinstance(result, dict) else None
        self.store.log(user_id=user_id, kind="button", text=action["label"], reply=raw[:2000],
                       tool_calls=[{"name": action["tool"], "args": action["args"], "result": raw[:2000]}],
                       error=error)
        if error:
            return False, f"No se pudo: {error}"[:190]
        self.store.mark_action_used(action["token"])
        return True, action["done_text"] or "Hecho ✅"
