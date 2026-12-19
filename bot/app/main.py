"""Punto de entrada: Telegram (long polling) + API HTTP en el mismo event loop.

    .venv/bin/python -m app.main
"""

import asyncio
import logging
import tempfile
from pathlib import Path

import uvicorn
from openai import AsyncOpenAI
from telegram import Update
from telegram.ext import Application, ContextTypes, MessageHandler, filters

from . import config
from .core import NO_ACCESS, BotCore, split_message
from .http_api import build_app
from .services import ServiceHub
from .store import InteractionStore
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


async def _reply(update: Update, text: str) -> None:
    for chunk in split_message(text):
        await update.message.reply_text(chunk)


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

    return [
        MessageHandler(filters.TEXT & ~filters.COMMAND, on_text),
        MessageHandler(filters.VOICE | filters.AUDIO, on_voice),
    ]


async def main() -> None:
    _check_config()
    llm = AsyncOpenAI(api_key=config.OPENAI_API_KEY)
    hub = ServiceHub(config.SERVICES, config.INTERNAL_TOKEN, config.SERVICE_TIMEOUT_S)
    telegram = Application.builder().token(config.TELEGRAM_TOKEN).build()

    async def send(chat_id: str, text: str) -> None:
        await telegram.bot.send_message(chat_id=int(chat_id), text=text)

    core = BotCore(llm, hub, BotUsers(config.USERS_FILE), InteractionStore(config.DB_FILE), send)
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
