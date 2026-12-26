"""Los datos se calculan desde hoy: tienen que salir bien cualquier día y a cualquier hora, no solo cuando se escribieron."""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parent.parent
# Cambia el reloj de Python antes de cargar nada, crea los datos y pide las pantallas que más dependen de la fecha.
SCRIPT = '''
import datetime as dt, sys, time
import apscheduler.schedulers.background, fastapi, fastapi.testclient, httpx, pyrage, pydantic, uvicorn   # con el reloj de verdad
import pydantic.v1
moment = dt.datetime.fromisoformat(sys.argv[1]).astimezone()
real_date, real_datetime, real_time = dt.date, dt.datetime, time.time
offset = moment.timestamp() - real_time()
class Kind(type):
    def __instancecheck__(cls, x): return isinstance(x, cls.__mro__[1])
class Datetime(real_datetime, metaclass=Kind):
    @classmethod
    def now(cls, tz=None): return cls.fromtimestamp(real_time() + offset, tz)
class Date(real_date, metaclass=Kind):
    @classmethod
    def today(cls): return cls.fromtimestamp(real_time() + offset)
dt.datetime, dt.date, time.time = Datetime, Date, lambda: real_time() + offset
from app import runtime
runtime.prepare(9)
from app import main
state = main.State()
try:
    main.build(state)
    client = fastapi.testclient.TestClient(runtime.load("services/finances", "main").app, headers={
        "X-Internal-Token": __import__("os").environ["INTERNAL_TOKEN"], "X-User-Id": runtime.USER_ID})
    dash = client.get("/api/dashboard").json()
    assert dash["month"] == moment.strftime("%Y-%m"), dash
    assert dash["current"]["income"] > 200_000 and dash["current"]["expense"] > 0, dash["current"]
    assert any(c["spent"] > c["budget"] > 0 for c in dash["by_category"])
    assert client.get("/api/payroll").json()["current"]["gross_cents"] > 0
    assert len(runtime.load("services/todos", "logic").store.todos()) == 18
    print("bien")
finally:
    runtime.clean()
'''


MOMENTS = ["2027-01-01T00:05", "2027-03-01T09:00", "2028-02-29T12:00", "2027-08-31T23:50", "2027-10-31T02:30",
           "2027-06-02T07:00", "2027-12-31T21:15"]


@pytest.fixture(scope="module")
def results():
    """De tres en tres: juntas tardan un tercio."""
    def run(moment):
        return subprocess.run([sys.executable, "-c", SCRIPT, moment], cwd=DEMO, capture_output=True, text=True, timeout=60)
    with ThreadPoolExecutor(3) as pool:
        return dict(zip(MOMENTS, pool.map(run, MOMENTS)))


@pytest.mark.parametrize("moment", MOMENTS)
def test_seed(results, moment):
    r = results[moment]
    assert r.stdout.strip().endswith("bien"), r.stderr[-1500:]
