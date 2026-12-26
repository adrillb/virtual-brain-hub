"""El bot sin Telegram ni OpenAI: acepta los avisos y las copias sin enviar nada, y enseña su actividad."""

import itertools
import random
from datetime import UTC, datetime

import httpx
from fastapi import APIRouter, Query, Request

from .runtime import NAMES, TIMEZONE, load


def _openai(request: httpx.Request) -> httpx.Response:
    """Responde como la API de consumo de OpenAI, con cifras inventadas (las mismas para cada día)."""
    start, end = (int(request.url.params[k]) for k in ("start_time", "end_time"))
    path = request.url.path.rsplit("/", 1)[-1]
    data = []
    for at in range(start, end, 86400):
        if at > datetime.now(UTC).timestamp():
            break
        rng = random.Random(at)
        n = rng.choice([0, 3, 5, 8, 11, 14])
        tokens = n * rng.randint(4000, 9000)
        if path == "costs":
            results = [{"line_item": "gpt-6-luna, input", "amount": {"value": tokens * 1.1e-7, "currency": "usd"}},
                       {"line_item": "gpt-6-luna, output", "amount": {"value": n * 1.6e-4, "currency": "usd"}},
                       {"line_item": "gpt-transcribe", "amount": {"value": n * 2.4e-4, "currency": "usd"}}] if n else []
        elif path == "completions":
            results = [{"model": "gpt-6-luna", "num_model_requests": n, "input_tokens": tokens,
                        "input_cached_tokens": round(tokens * .62), "output_tokens": n * 190}] if n else []
        else:
            results = [{"model": "gpt-transcribe", "num_model_requests": n // 4, "seconds": n // 4 * 7}] if n >= 4 else []
        data.append({"start_time": at, "end_time": at + 86400, "results": results})
    return httpx.Response(200, json={"data": data, "has_more": False})


def build_router() -> APIRouter:
    config = load("bot", "config")
    store = load("bot", "store").InteractionStore(config.DB_FILE)
    usage = load("bot", "openai_usage").OpenAIUsage("demo", httpx.MockTransport(_openai))
    router = APIRouter()
    ids = itertools.count(1000)

    @router.post("/notify")
    async def notify(_: Request) -> dict:
        return {"sent": True}

    @router.post("/notify/tidy")
    async def tidy(_: Request) -> dict:
        return {"deleted": 0}

    @router.post("/backup/send")
    async def backup_send(_: Request) -> dict:
        return {"message_id": next(ids)}

    @router.post("/backup/delete")
    async def backup_delete(_: Request) -> dict:
        return {"deleted": True}

    @router.get("/api/activity")
    def activity(days: int = Query(30, ge=1, le=365)) -> dict:
        return store.activity(days=days, tz_name=TIMEZONE, names=NAMES, price_in=config.PRICE_INPUT_EUR_PER_1M,
                              price_out=config.PRICE_OUTPUT_EUR_PER_1M)

    @router.get("/api/interactions")
    def interactions(limit: int = Query(50, ge=1, le=500)) -> dict:
        return {"interactions": store.recent(limit)}

    @router.get("/api/openai-usage")
    async def openai_usage(days: int = Query(30, ge=1, le=180)) -> dict:
        return await usage.get(days)

    return router
