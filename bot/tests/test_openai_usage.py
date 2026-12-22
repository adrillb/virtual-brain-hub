import asyncio
import os
from datetime import UTC, datetime, timedelta

import httpx
import pytest

os.environ.setdefault("INTERNAL_TOKEN", "test-token")

from svc_common import ServiceError  # noqa: E402

from app.openai_usage import OpenAIUsage  # noqa: E402

TODAY = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def bucket(day, *results):
    return {"start_time": int(day.timestamp()), "results": list(results)}


class FakeOpenAI:
    def __init__(self):
        self.calls, self.status = [], 200

    def __call__(self, request):
        q = request.url.params
        self.calls.append((request.url.path, q))
        assert request.method == "GET" and request.headers["Authorization"] == "Bearer sk-admin-x"
        assert int(q["limit"]) <= 31 and int(q["end_time"]) - int(q["start_time"]) <= 31 * 86400
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"message": "sk-admin-x"}})
        days = {
            "/v1/organization/costs": [
                bucket(TODAY, {"amount": {"value": 0.002, "currency": "usd"}, "line_item": "gpt-6-luna, input"},
                       {"amount": {"value": 0.001, "currency": "usd"}, "line_item": "gpt-6-luna, output", "model": "gpt-6-luna"}),
                bucket(TODAY - timedelta(days=40), {"amount": {"value": 5, "currency": "usd"}, "line_item": "viejo"})],
            "/v1/organization/usage/completions": [
                bucket(TODAY, {"model": "gpt-6-luna", "num_model_requests": 3, "input_tokens": 100,
                               "input_cached_tokens": 40, "output_tokens": 10})],
            "/v1/organization/usage/audio_transcriptions": [
                bucket(TODAY, {"model": "gpt-transcribe", "num_model_requests": 1, "seconds": 5})],
        }[request.url.path]
        data = [b for b in days if int(q["start_time"]) <= b["start_time"] < int(q["end_time"])]
        # Dos páginas, para comprobar que se siguen.
        if "page" not in q:
            return httpx.Response(200, json={"data": [], "has_more": True, "next_page": "p2"})
        return httpx.Response(200, json={"data": data, "has_more": False, "next_page": None})


def make(fake, key="sk-admin-x"):
    return OpenAIUsage(key, transport=httpx.MockTransport(fake))


def test_without_key_asks_nothing():
    fake = FakeOpenAI()
    assert asyncio.run(make(fake, "").get(7)) == {"configured": False}
    assert fake.calls == []


def test_totals_models_and_cache():
    fake = FakeOpenAI()
    usage = make(fake)

    async def twice():
        return await usage.get(7), len(fake.calls), await usage.get(7)

    d, calls, again = asyncio.run(twice())
    assert again is d and len(fake.calls) == calls          # la segunda sale de la caché
    assert len(d["days"]) == 7 and d["days"][-1]["cost"] == 0.003 and d["currency"] == "USD"
    assert d["totals"] == {"cost": 0.003, "requests": 4, "input_tokens": 100, "cached_tokens": 40, "output_tokens": 10,
                           "audio_seconds": 5}
    assert d["month_cost"] == 0.003                         # lo de hace 40 días no es de este mes
    assert [m["model"] for m in d["models"]] == ["gpt-6-luna", "gpt-transcribe"]
    assert asyncio.run(make(FakeOpenAI()).get(90))["totals"]["cost"] == 5.003


def test_errors_do_not_leak_the_key_and_keep_old_data():
    fake = FakeOpenAI()
    fake.status = 401
    with pytest.raises(ServiceError) as err:
        asyncio.run(make(fake).get(7))
    assert "clave" in err.value.message and "sk-admin" not in err.value.message

    async def goes_down():
        ok = FakeOpenAI()
        usage = make(ok)
        await usage.get(7)
        usage._cache[7] = (float("-inf"), usage._cache[7][1])
        ok.status = 500
        return await usage.get(7)

    assert asyncio.run(goes_down())["stale"] is True
