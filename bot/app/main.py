"""Punto de entrada: Telegram (long polling) + API HTTP en el mismo event loop.

    .venv/bin/python -m app.main
"""

import asyncio
import html
import logging
import tempfile
from pathlib import Path

import uvicorn
from openai import AsyncOpenAI
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import Application, CallbackQueryHandler, ContextTypes, MessageHandler, filters

from . import config
from .core import ACTION_PREFIX, MENU_PREFIX, NO_ACCESS, BotCore, split_message
from .http_api import build_app
from .services import ServiceHub
from .store import InteractionStore
from .telegram_format import plain, to_html
from .users import BotUsers

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("bot")


def _check_config() -> None:
    missing = [k for k, v in {
        "BOT_TELEGRAM_TOKEN": config.TELEGRAM_TOKEN,
        "OPENAI_API_KEY": config.OPENAI_API_KEY,
        "INTERNAL_TOKEN": config.INTERNAL_TOKEN,
        "SERVICES": config.SERVICES,
    }.items() if not v]
    if missing:
        raise SystemExit(f"Faltan variables de entorno: {', '.join(missing)}")


# Se trocea con margen: el HTML (etiquetas y &amp;...) ocupa más que el texto y Telegram corta en 4096.
FORMATTED_LIMIT = 3500


async def _send_formatted(send, chunk: str):
    """Envía con formato (HTML de Telegram); si Telegram lo rechaza, como texto plano."""
    try:
        return await send(to_html(chunk), ParseMode.HTML)
    except BadRequest as exc:
        logger.warning("[Formato] Telegram rechazó el HTML (%s); se envía sin formato", exc)
        return await send(plain(chunk), None)


async def _reply(update: Update, text: str) -> None:
    for chunk in split_message(text, FORMATTED_LIMIT):
        await _send_formatted(lambda t, mode: update.message.reply_text(t, parse_mode=mode), chunk)


def build_handlers(core: BotCore, llm: AsyncOpenAI):
    async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = str(update.effective_user.id)
        logger.info("[Pregunta] user=%s: %s", user_id, update.message.text)
        if not core.is_allowed(user_id):
            await _reply(update, NO_ACCESS)
            return
        await context.bot.send_chat_action(update.effective_chat.id, "typing")
        await _reply(update, await core.handle_text(user_id, update.message.text))

    async def on_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user_id = str(update.effective_user.id)
        if not core.is_allowed(user_id):
            await _reply(update, NO_ACCESS)
            return
        await context.bot.send_chat_action(update.effective_chat.id, "typing")
        voice = update.message.voice or update.message.audio
        tg_file = await context.bot.get_file(voice.file_id)
        suffix = ".ogg" if update.message.voice else ".mp3"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / f"audio{suffix}"
            await tg_file.download_to_drive(path)
            try:
                with path.open("rb") as audio:
                    text = (await llm.audio.transcriptions.create(model=config.TRANSCRIPTION_MODEL, file=audio)).text
            except Exception as exc:
                logger.exception("[Audio] fallo transcribiendo")
                await _reply(update, f"⚠️ No he podido transcribir el audio: {exc}")
                return
        text = text.strip()
        logger.info("[Pregunta] user=%s (voz): %s", user_id, text)
        if not text:
            await _reply(update, "No he podido entender el audio. ¿Puedes repetirlo?")
            return
        await _reply(update, await core.handle_text(user_id, text, kind="voice"))

    async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        user_id = str(query.from_user.id)
        ok, text = await core.run_action(user_id, query.data or "",
                                         query.message.message_id if query.message else None)
        logger.info("[Botón] user=%s ok=%s: %s", user_id, ok, text)
        await query.answer(text, show_alert=not ok)
        if ok and query.message:
            # Quita el botón y deja constancia en el propio aviso. Los que hacen lo mismo con otra cosa se quedan
            # (varios cumpleaños en un mensaje); las alternativas (✅ Hecho / 👀 Visto) se van con el pulsado.
            rows = query.message.reply_markup.inline_keyboard if query.message.reply_markup else []
            left = core.keys_left([(b.text, b.callback_data) for row in rows for b in row], query.data)
            markup = _keyboard(left) if left else None
            try:
                await query.edit_message_text(f"{query.message.text_html}\n\n<i>{html.escape(text)}</i>",
                                              parse_mode=ParseMode.HTML, reply_markup=markup)
            except BadRequest as exc:
                logger.warning("[Botón] no se pudo editar el mensaje: %s", exc)
                await query.edit_message_reply_markup(markup)

    async def on_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        keys = core.menu_keys(str(query.from_user.id), query.data or "")
        if keys is None:
            await query.answer("Este botón ya no es válido.", show_alert=True)
            return
        await query.answer()
        try:
            await query.edit_message_reply_markup(_keyboard(keys))
        except BadRequest as exc:      # doble pulsación: ya se estaban viendo
            logger.info("[Botón] menú sin cambios: %s", exc)

    async def on_channel_post(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat = update.effective_chat
        logger.info("[Canal] publicación en «%s»: BOT_BACKUP_CHAT_ID=%s", chat.title, chat.id)

    return [
        # Primero: los mensajes de canales no tienen usuario y no son conversaciones con el bot.
        MessageHandler(filters.UpdateType.CHANNEL_POSTS, on_channel_post),
        MessageHandler(filters.TEXT & ~filters.COMMAND, on_text),
        MessageHandler(filters.VOICE | filters.AUDIO, on_voice),
        CallbackQueryHandler(on_button, pattern=f"^{ACTION_PREFIX}"),
        CallbackQueryHandler(on_menu, pattern=f"^{MENU_PREFIX}"),
    ]


class BackupChannel:
    """El canal privado de copias de seguridad."""

    def __init__(self, telegram: Application, chat_id: str):
        self.telegram, self.chat_id = telegram, int(chat_id)

    async def send_document(self, filename: str, data: bytes, caption: str) -> int:
        msg = await self.telegram.bot.send_document(self.chat_id, document=data, filename=filename,
                                                    caption=caption or None, disable_notification=True)
        return msg.message_id

    async def delete(self, message_id: int) -> None:
        await self.telegram.bot.delete_message(self.chat_id, message_id)


def _keyboard(buttons: list[tuple[str, str]]) -> InlineKeyboardMarkup:
    """Uno o dos botones van en la misma fila; más, uno por fila para que se lea el texto.
    Con menú (aplazar) los textos son cortos: de dos en dos."""
    keys = [InlineKeyboardButton(t, callback_data=d) for t, d in buttons]
    per_row = 2 if len(keys) <= 2 or any(d.startswith(MENU_PREFIX) for _, d in buttons) else 1
    return InlineKeyboardMarkup([keys[i:i + per_row] for i in range(0, len(keys), per_row)])


async def main() -> None:
    _check_config()
    llm = AsyncOpenAI(api_key=config.OPENAI_API_KEY)
    hub = ServiceHub(config.SERVICES, config.INTERNAL_TOKEN, config.SERVICE_TIMEOUT_S)
    telegram = Application.builder().token(config.TELEGRAM_TOKEN).build()

    async def send(chat_id: str, text: str, buttons: list[tuple[str, str]] | None = None) -> list[int]:
        ids = []
        chunks = split_message(text, FORMATTED_LIMIT)
        markup = _keyboard(buttons) if buttons else None
        for i, chunk in enumerate(chunks):
            extra = markup if i == len(chunks) - 1 else None
            msg = await _send_formatted(
                lambda t, mode, extra=extra: telegram.bot.send_message(
                    chat_id=int(chat_id), text=t, parse_mode=mode, reply_markup=extra), chunk)
            ids.append(msg.message_id)
        return ids

    async def delete(chat_id: str, message_id: int) -> None:
        await telegram.bot.delete_message(int(chat_id), message_id)

    core = BotCore(llm, hub, BotUsers(config.USERS_FILE), InteractionStore(config.DB_FILE), send,
                   channel=BackupChannel(telegram, config.BACKUP_CHAT_ID) if config.BACKUP_CHAT_ID else None,
                   delete=delete)
    for handler in build_handlers(core, llm):
        telegram.add_handler(handler)

    server = uvicorn.Server(uvicorn.Config(
        build_app(core), host="127.0.0.1", port=config.PORT, access_log=False, log_config=None,
    ))
    async with telegram:
        await telegram.start()
        await telegram.updater.start_polling()
        logger.info("Bot en marcha. Servicios: %s", ", ".join(config.SERVICES))
        try:
            await server.serve()   # termina con SIGINT/SIGTERM
        finally:
            await telegram.updater.stop()
            await telegram.stop()
            await hub.aclose()


if __name__ == "__main__":
    asyncio.run(main())
