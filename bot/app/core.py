"""Lógica del bot independiente de Telegram (para poder probarla sin red)."""

import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from . import agent
from .services import ServiceHub
from .store import InteractionStore
from .users import BotUsers

logger = logging.getLogger(__name__)

TELEGRAM_LIMIT = 4096
NO_ACCESS = "No tienes acceso a este bot."

# (chat_id, texto, botones): botones = [(texto, callback_data)] o None
# Devuelve los identificadores de los mensajes enviados.
Sender = Callable[..., Awaitable[list[int] | None]]

ACTION_PREFIX = "a:"
MENU_PREFIX = "m:"      # botones que solo cambian los botones del mensaje


@dataclass
class Button:
    """Botón de un aviso: al pulsarlo, el bot ejecuta `tool` (servicio__tool) como el usuario.
    Con `options` no ejecuta nada: enseña esos botones en el mismo mensaje, con uno para volver."""

    text: str
    tool: str = ""
    args: dict = field(default_factory=dict)
    done_text: str | None = None
    options: list["Button"] = field(default_factory=list)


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
    def __init__(self, llm, hub: ServiceHub, users: BotUsers, store: InteractionStore, send: Sender, channel=None,
                 delete=None):
        self.llm, self.hub, self.users, self.store, self.send = llm, hub, users, store, send
        # Canal privado de copias de seguridad: objeto con send_document(...) y delete(...), o None.
        self.channel = channel
        self.delete = delete        # async (chat_id, message_id): borra un mensaje del chat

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

    async def notify(self, user_id: str, text: str, buttons: list[Button] | None = None,
                     group: str | None = None) -> None:
        """group: los mensajes de un mismo aviso (sus repeticiones), para poder dejar solo uno al completarlo."""
        chunks = split_message(text)
        keyboard = None
        if buttons:
            keyboard = self._save_keyboard(user_id, buttons)
        ids: list[int] = []
        for i, chunk in enumerate(chunks):
            if keyboard and i == len(chunks) - 1:
                ids += await self.send(user_id, chunk, keyboard) or []   # los botones van en el último trozo
            else:
                ids += await self.send(user_id, chunk) or []
        if group and ids:
            self.store.save_sent(user_id, group, ids)

    def _save_keyboard(self, user_id: str, buttons: list[Button]) -> list[tuple[str, str]]:
        def action(b: Button) -> tuple[str, str]:
            return b.text, ACTION_PREFIX + self.store.save_action(
                user_id=user_id, tool=b.tool, args=b.args, label=b.text, done_text=b.done_text)

        def menu(label: str, keys: list) -> str:
            return MENU_PREFIX + self.store.save_action(user_id=user_id, tool="", args={"keys": keys}, label=label,
                                                        done_text=None)

        keys = [(b.text, menu(b.text, [])) if b.options else action(b) for b in buttons]
        for b, (_, data) in zip(buttons, keys):
            if b.options:
                # El menú necesita el teclado completo para volver, así que se rellena al final.
                options = [*map(action, b.options), ("← Volver", menu("← Volver", keys))]
                self.store.set_action_args(data.removeprefix(MENU_PREFIX), {"keys": options})
        return keys

    def menu_keys(self, user_id: str, data: str) -> list[tuple[str, str]] | None:
        """Botones que debe enseñar el mensaje al pulsar uno de menú; None si no es suyo o ya no existe."""
        action = self.store.get_action(data.removeprefix(MENU_PREFIX))
        if action is None or action["user_id"] != user_id or not self.is_allowed(user_id):
            return None
        return [(text, d) for text, d in action["args"].get("keys", [])] or None

    def keys_left(self, keys: list[tuple[str, str]], pressed: str) -> list[tuple[str, str]]:
        """Botones que se quedan tras pulsar uno. Los de un menú son alternativas: se van todos."""
        if any(d.startswith(MENU_PREFIX) for _, d in keys):
            return []
        return [(t, d) for t, d in keys if self.same_tool(d, pressed)]

    async def tidy(self, user_id: str, group: str) -> int:
        """Aviso completado fuera del botón (web o por mensaje): deja solo el último. Devuelve los borrados."""
        rows = self.store.take_sent(user_id, group)
        return await self._delete_others(user_id, rows, rows[-1][0]) if rows else 0

    async def _delete_others(self, user_id: str, rows: list[tuple[int, int, str]], keep: int) -> int:
        batch = next((b for m, b, _ in rows if m == keep), None)
        deleted = 0
        for message_id, b, _ in rows:
            if b == batch or self.delete is None:
                continue
            try:
                await self.delete(user_id, message_id)
                deleted += 1
            except Exception as exc:        # ya borrado a mano, o de hace más de 48 h
                logger.info("[Avisos] no se pudo borrar el mensaje %s: %s", message_id, exc)
        return deleted

    def same_tool(self, data: str, pressed: str) -> bool:
        """Si otro botón del mensaje, sin usar, hace lo mismo que el pulsado pero con otra cosa."""
        if data == pressed:
            return False
        a, b = (self.store.get_action(d.removeprefix(ACTION_PREFIX)) for d in (data, pressed))
        return bool(a and b and a["tool"] == b["tool"] and not a["used_at"])

    def _restore(self, user_id: str, group: str | None, rows: list[tuple[int, int, str]]) -> None:
        for batch in dict.fromkeys(b for _, b, _ in rows):
            mine = [r for r in rows if r[1] == batch]
            self.store.save_sent(user_id, group, [m for m, _, _ in mine], mine[0][2])

    async def run_action(self, user_id: str, data: str, message_id: int | None = None) -> tuple[bool, str]:
        """Ejecuta el botón pulsado. Devuelve (hecho, texto corto para Telegram).
        Si su mensaje es una de las repeticiones de un aviso, borra las demás."""
        action = self.store.get_action(data.removeprefix(ACTION_PREFIX))
        if action is None:
            return False, "Este botón ya no es válido."
        if action["user_id"] != user_id or not self.is_allowed(user_id):
            logger.warning("[Botón] user=%s intentó usar un botón de %s", user_id, action["user_id"])
            return False, "Este botón no es tuyo."
        if action["used_at"]:
            return False, "Ya estaba hecho."
        # Pasa por el servicio como cualquier tool: mismos permisos que un mensaje normal.
        # Antes de ejecutarla se apartan los mensajes del aviso: el servicio también pide ordenar al completarlo,
        # y se quedaría con el último en lugar de con el pulsado.
        group = self.store.group_of(user_id, message_id) if message_id else None
        rows = self.store.take_sent(user_id, group) if group else []
        try:
            raw = await self.hub.call_tool(action["tool"], action["args"], user_id)
        except Exception:
            self._restore(user_id, group, rows)
            raise
        try:
            result = json.loads(raw)
        except ValueError:
            result = None
        error = result.get("error") if isinstance(result, dict) else None
        self.store.log(user_id=user_id, kind="button", text=action["label"], reply=raw[:2000],
                       tool_calls=[{"name": action["tool"], "args": action["args"], "result": raw[:2000]}],
                       error=error)
        if error:
            self._restore(user_id, group, rows)
            return False, f"No se pudo: {error}"[:190]
        self.store.mark_action_used(action["token"])
        # El servicio puede precisar el texto (hasta cuándo se aplaza) y decir que el aviso sigue pendiente.
        extra = result if isinstance(result, dict) else {}
        if rows:
            await self._delete_others(user_id, rows, message_id)
            if extra.get("button_pending"):      # sigue en el grupo: se borrará cuando se complete
                batch = next((b for m, b, _ in rows if m == message_id), None)
                self._restore(user_id, group, [r for r in rows if r[1] == batch])
        return True, extra.get("button_text") or action["done_text"] or "Hecho ✅"
