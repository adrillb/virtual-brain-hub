"""Consumo real de OpenAI (Usage y Costs API de la organización), para la sección Bot de la web.

Necesita OPENAI_ADMIN_KEY, que solo se usa aquí y solo para leer. Sin clave, la web sigue con la estimación.
Los importes son los de OpenAI, en dólares, y de toda la organización. Los días son UTC, como los da su API.
"""

import asyncio
import logging
import time
from datetime import UTC, datetime, timedelta

import httpx

from svc_common import ServiceError

from . import config

logger = logging.getLogger(__name__)

BASE_URL = "https://api.openai.com/v1/organization"
CACHE_S = 600          # OpenAI no actualiza al segundo: no hace falta preguntarle en cada visita
CHUNK_DAYS = 30        # la API da como mucho 31 días por petición; se piden trozos a la vez


class OpenAIUsage:
    def __init__(self, key: str | None = None, transport: httpx.AsyncBaseTransport | None = None):
        self.key = config.OPENAI_ADMIN_KEY if key is None else key
        self._transport = transport
        self._cache: dict[int, tuple[float, dict]] = {}
        self._lock = asyncio.Lock()

    async def get(self, days: int) -> dict:
        if not self.key:
            return {"configured": False}
        async with self._lock:
            cached = self._cache.get(days)
            if cached and time.monotonic() - cached[0] < CACHE_S:
                return cached[1]
            try:
                data = await self._load(days)
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                logger.warning("[OpenAI] la API de consumo respondió %s", status)
                if status in (401, 403):
                    raise ServiceError("openai_key_rejected", "OpenAI no acepta la clave de administración (¿caducada o sin permiso de uso?)", 502)
                if cached:
                    return {**cached[1], "stale": True}
                raise ServiceError("openai_unavailable", f"OpenAI respondió con un error ({status})", 502)
            except (httpx.HTTPError, KeyError, ValueError, TypeError) as exc:
                logger.warning("[OpenAI] no se pudo leer el consumo: %s", type(exc).__name__)
                if cached:
                    return {**cached[1], "stale": True}
                raise ServiceError("openai_unavailable", "No se pudo leer el consumo de OpenAI", 502)
            self._cache[days] = (time.monotonic(), data)
            return data

    async def _buckets(self, http: httpx.AsyncClient, path: str, start: datetime, end: datetime, group: str) -> list[dict]:
        """Todos los días de [start, end), pidiendo los trozos a la vez."""
        async def chunk(a: datetime) -> list[dict]:
            params = {"start_time": int(a.timestamp()), "end_time": int(min(a + timedelta(days=CHUNK_DAYS), end).timestamp()),
                      "bucket_width": "1d", "limit": 31, "group_by": [group]}
            out: list[dict] = []
            for _ in range(20):
                resp = await http.get(f"{BASE_URL}/{path}", params=params)
                resp.raise_for_status()
                body = resp.json()
                out += body["data"]
                if not body.get("has_more") or not body.get("next_page"):
                    break
                params["page"] = body["next_page"]
            return out

        starts = []
        while start < end:
            starts.append(start)
            start += timedelta(days=CHUNK_DAYS)
        return [b for part in await asyncio.gather(*(chunk(a) for a in starts)) for b in part]

    async def _load(self, days: int) -> dict:
        today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        first, end = today - timedelta(days=days - 1), today + timedelta(days=1)
        month = today.replace(day=1)
        async with httpx.AsyncClient(headers={"Authorization": f"Bearer {self.key}"}, timeout=12,
                                     transport=self._transport) as http:
            costs, texts, audios = await asyncio.gather(
                self._buckets(http, "costs", min(first, month), end, "line_item"),
                self._buckets(http, "usage/completions", first, end, "model"),
                self._buckets(http, "usage/audio_transcriptions", first, end, "model"),
            )

        empty = {"cost": 0.0, "requests": 0, "input_tokens": 0, "cached_tokens": 0, "output_tokens": 0, "audio_seconds": 0}
        per_day = {(first + timedelta(days=i)).date().isoformat(): dict(empty) for i in range(days)}
        models: dict[str, dict] = {}
        month_cost = 0.0
        currency = "usd"

        def rows(buckets):
            for b in buckets:
                day = datetime.fromtimestamp(b["start_time"], UTC).date().isoformat()
                for r in b["results"]:
                    yield day, r

        def add(day: str, model: str, **values) -> None:
            if day not in per_day:
                return
            for target in (per_day[day], models.setdefault(model, dict(empty))):
                for k, v in values.items():
                    target[k] += v

        for day, r in rows(costs):
            value = float(r["amount"]["value"] or 0)
            currency = r["amount"].get("currency") or currency
            if day >= month.date().isoformat():
                month_cost += value
            add(day, r.get("model") or (r.get("line_item") or "Otros").split(",")[0], cost=value)
        for day, r in rows(texts):
            add(day, r.get("model") or "Otros", requests=r.get("num_model_requests") or 0, input_tokens=r.get("input_tokens") or 0,
                cached_tokens=r.get("input_cached_tokens") or 0, output_tokens=r.get("output_tokens") or 0)
        for day, r in rows(audios):
            add(day, r.get("model") or "Otros", requests=r.get("num_model_requests") or 0, audio_seconds=r.get("seconds") or 0)

        series = [{"date": d, **v, "cost": round(v["cost"], 6)} for d, v in per_day.items()]
        return {
            "configured": True,
            "stale": False,
            "currency": currency.upper(),
            "from": series[0]["date"],
            "to": series[-1]["date"],
            "days": series,
            "totals": {k: (round(sum(d[k] for d in per_day.values()), 6)) for k in empty},
            "month_cost": round(month_cost, 6),
            "models": sorted(({"model": m, **v, "cost": round(v["cost"], 6)} for m, v in models.items()),
                             key=lambda m: (-m["cost"], -m["requests"])),
            "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
