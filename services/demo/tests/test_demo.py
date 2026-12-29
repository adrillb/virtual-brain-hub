"""La demostración de verdad, en su propio proceso: que arranque aislada, enseñe datos en todo y empiece de cero."""

import json
import os
import re
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parent.parent
SECRET = "clave-de-verdad-que-no-debe-aparecer"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Demo:
    def __init__(self, tmp: str, **env):
        self.port, self.tmp = _free_port(), Path(tmp)
        self.process = subprocess.Popen(
            [sys.executable, "-m", "app.main"], cwd=DEMO, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            env={**os.environ, "TMPDIR": tmp, "VBH_DEMO_PORT": str(self.port), "INTERNAL_TOKEN": SECRET,
                 "BOT_TELEGRAM_TOKEN": SECRET, "MEISTERTASK_TOKEN": SECRET, "BOT_URL": "http://127.0.0.1:8100", **env})
        self.boot = self.wait()

    def call(self, path: str, body: dict | None = None, method: str | None = None):
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method,
                                         data=None if body is None else json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=15) as r:
            return json.loads(r.read())

    def api(self, path: str, body: dict | None = None):
        return self.call(f"/api/{path}", body)

    def wait(self, other_than: str | None = None) -> str:
        for _ in range(150):
            assert self.process.poll() is None, "la demostración se ha cerrado"
            try:
                boot = self.call("/demo/status")["boot"]
                if boot != other_than:
                    return boot
            except (OSError, ValueError):
                pass
            time.sleep(.2)
        raise AssertionError("la demostración no arranca")

    @property
    def folders(self) -> list[Path]:
        return list(self.tmp.glob("vbh-demo-*"))

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.send_signal(signal.SIGTERM)
        self.process.wait(20)


@pytest.fixture(scope="module")
def demo():
    with tempfile.TemporaryDirectory() as tmp:
        d = Demo(tmp)
        yield d
        d.close()
        assert d.folders == []                          # no deja nada atrás


def test_every_page_has_data(demo):
    todos = demo.api("todos/todos?done_days=0")["todos"]
    assert {t["horizon"] for t in todos} == {"today", "tomorrow", "next_3_days", "week", "month", "date", "long_term"}
    assert any(t["overdue"] for t in todos)
    assert any(i.get("linked_id") for t in todos for i in t["items"])
    assert demo.api("todos/todos/done")["todos"]
    goals = demo.api("todos/goals")["goals"]
    assert any(g["milestones"] for g in goals) and any(g["done_at"] for g in goals)

    reminders = demo.api("todos/reminders")["reminders"]
    assert {r["repeat"] for r in reminders} == {"none", "daily", "weekdays", "weekly", "monthly", "yearly"}
    for state in ("urgent", "waiting", "snoozed", "active"):
        assert any(r[state] for r in reminders), state
    assert any(not r["active"] for r in reminders)
    people = demo.api("todos/people")["people"]
    assert any(p["note"] for p in people)
    dates = [d for p in people for d in p["dates"]]
    assert {d["kind"] for d in dates} == {"birthday", "saint"}
    assert any(d["days_left"] == 0 for d in dates) and any(d["greeted"] for d in dates)

    tasks = demo.api("tasks/dashboard?days=7")
    assert tasks["overdue"] and tasks["due_today"] and tasks["upcoming"]
    summary = demo.api("tasks/daily-summary")["text"]
    assert "ToDos" in summary and "Finanzas" in summary
    index = demo.api("tasks/search-index?include_done=true")["tasks"]
    assert any(re.search("cumple", t["section_name"], re.I) for t in index)     # para «Traer de MeisterTask»

    bot = demo.api("bot/activity?days=30")
    assert bot["totals"]["messages"] and bot["totals"]["voice"] and bot["recent_errors"] and len(bot["by_user"]) == 2
    assert demo.api("bot/openai-usage?days=30")["totals"]["cost"] > 0
    backups = demo.api("backups/status")
    assert backups["last"]["ok"] and len(backups["files"]) > 5 and backups["key_configured"]
    assert demo.api("backups/sd-image")["saved"]


def test_todo_linked_with_meister(demo):
    todos = lambda: demo.api("todos/todos?done_days=0")["todos"]  # noqa: E731
    linked = next(t for t in todos() if t["mt_task_id"])
    open_ids = lambda: {t["id"] for t in demo.api("tasks/search-index?refresh=true&include_done=false")["tasks"]}  # noqa: E731
    assert linked["mt_task_id"] in open_ids()
    todo = next(t for t in todos() if t["title"] == "Cambiar el filtro del agua")
    section = demo.api("todos/meister")["projects"][0]["sections"][0]["id"]
    task = demo.api("todos/todos/meister", {"id": todo["id"], "section_id": section})["todo"]["mt_task_id"]
    assert task in open_ids() and demo.api("todos/meister")["last_section_id"] == section


def test_finances_show_every_case(demo):
    txns = demo.api("finances/transactions")["transactions"]
    assert {t["type"] for t in txns} == {"expense", "income", "set_aside"}
    assert len({t["category"] for t in txns if t["type"] == "expense"}) == 14      # todas las categorías
    assert any(t.get("split_pending") for t in txns) and any(t.get("debt_id") for t in txns) and any(t.get("goal_id") for t in txns)
    dash = demo.api("finances/dashboard")
    assert dash["wealth"] and dash["targets"]["savings"]["target"]
    assert any(c["spent"] > c["budget"] > 0 for c in dash["by_category"])
    assert [d for d in dash["debts"] if d["remaining_cents"] == 0] and [d for d in dash["debts"] if d["remaining_cents"]]
    goals = demo.api("finances/goals")["goals"]
    assert any(g["done"] for g in goals) and any(not g["done"] for g in goals)

    year = int(time.strftime("%Y"))
    last = demo.api(f"finances/payroll?year={year - 1}")
    assert last["unlinked"] and last["mismatches"]
    assert {p["kind"] for y in (year - 2, year - 1) for p in demo.api(f"finances/payroll?year={y}")["payslips"]} >= {"month", "extra", "settlement"}


def test_archive_has_everything(demo):
    data = demo.api("archive/overview")
    by_collection = {c["name"]: [e for e in data["entries"] if e["collection_id"] == c["id"]] for c in data["collections"]}
    assert all(any(e["done"] for e in es) and any(not e["done"] for e in es) for es in by_collection.values())
    assert any(e["parent_id"] for e in data["entries"]) and any(len(e["visits"]) > 1 for e in data["entries"])
    assert any(v["day"] is None for e in data["entries"] for v in e["visits"])
    used = {f for e in data["entries"] for f in e["values"]}
    assert used == {str(f["id"]) for c in data["collections"] for f in c["fields"]}        # un ejemplo de cada campo
    added = demo.api("archive/entries", {"collection_id": data["collections"][0]["id"], "title": "Otro sitio"})["entry"]
    assert demo.api("archive/entries/delete", {"id": added["id"]}) == {"deleted": added["id"]}


def test_pi_is_invented(demo):
    system = demo.api("system")
    assert [s["name"] for s in system["services"]] == ["web", "tasks", "finances", "todos", "archive", "backups", "bot"]
    assert all(s["ok"] for s in system["services"])
    assert system["pi"]["memory_mb"]["total"] == 1845
    assert {e["sudden"] for e in system["reboots"]["events"]} == {True, False}
    assert {c["cause"] for c in demo.api("network?hours=720")["cuts"]} == {"wifi", "internet"}


def test_buttons_work_without_sending_anything(demo):
    assert demo.api("tasks/daily-summary/send", {}) is not None
    assert demo.api("watchdog/test", {}) == {"sent": True}
    record = demo.api("backups/run", {"channel": True})["record"]
    assert record["ok"] and record["channel"]["ok"]
    with pytest.raises(urllib.error.HTTPError) as e:        # la web sigue sin poder cambiar lo que no toca
        demo.api("finances/summary", {})
    assert e.value.code == 405


def test_nothing_real_gets_in(demo):
    """Ni las variables heredadas ni los ficheros de verdad: todo sale de su carpeta temporal."""
    folder, = demo.folders
    pid = demo.process.pid
    opened = [os.readlink(f) for f in Path(f"/proc/{pid}/fd").iterdir() if f.is_symlink()]
    databases = [f for f in opened if ".db" in f]
    assert databases and all(f.startswith(str(folder)) for f in databases)
    for path in folder.rglob("*"):
        if path.is_file() and path.stat().st_size < 20_000_000:
            assert SECRET.encode() not in path.read_bytes(), path
    for name in ("finances", "todos", "archive"):
        assert sqlite3.connect(folder / f"services/{name}/{name}.db").execute("PRAGMA quick_check").fetchone() == ("ok",)
    with pytest.raises(urllib.error.HTTPError) as e:        # los servicios internos siguen pidiendo su token
        demo.call("/svc/finances/api/dashboard")
    assert e.value.code == 401


def test_reset_starts_over(demo):
    before = len(demo.api("todos/todos?done_days=0")["todos"])
    demo.api("todos/todos", {"title": "Algo de prueba", "horizon": "today"})
    assert len(demo.api("todos/todos?done_days=0")["todos"]) == before + 1
    old = demo.call("/demo/status")
    assert old["fresh"] is False
    assert demo.call("/demo/reset", {})["ready"] is False
    demo.wait(other_than=old["boot"])
    assert len(demo.api("todos/todos?done_days=0")["todos"]) == before
    assert demo.call("/demo/reset", {})["ready"] is True    # sin cambios no hace falta repetirlo
    assert len(demo.folders) == 1


def test_turns_off_when_idle():
    with tempfile.TemporaryDirectory() as tmp:
        d = Demo(tmp, VBH_DEMO_IDLE_S="3")
        try:
            assert d.process.wait(20) == 0
            assert d.folders == []
        finally:
            d.close()


def test_repository_names_only_example_links():
    """Los enlaces inventados no llevan a ninguna web de nadie."""
    for path in (DEMO / "app").glob("*.py"):
        for host in re.findall(r"https?://([a-z0-9.-]+)", path.read_text()):
            assert host in {"example.com", "127.0.0.1"}, f"{path.name}: {host}"
