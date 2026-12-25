import asyncio
import json
import os
from types import SimpleNamespace as NS

import httpx
import pytest

os.environ.setdefault("INTERNAL_TOKEN", "test-token")

from fastapi.testclient import TestClient  # noqa: E402

from app import agent, config  # noqa: E402
from app.core import NO_ACCESS, BotCore, Button, split_message  # noqa: E402
from app.http_api import build_app  # noqa: E402
from app.services import ServiceHub  # noqa: E402
from app.store import InteractionStore  # noqa: E402
from app.users import BotUsers  # noqa: E402

ADMIN, GUEST = "1", "2"


# --- Servicio de tareas simulado -------------------------------------------------

def fake_services(request: httpx.Request) -> httpx.Response:
    assert request.headers["X-Internal-Token"] == "test-token"
    if request.url.host == "down":
        raise httpx.ConnectError("caído")
    path, user = request.url.path, request.headers.get("X-User-Id")
    if path == "/tools":
        tools = [{"name": "get_projects", "description": "Lista", "parameters": {"type": "object", "properties": {}}}]
        return httpx.Response(200, json={"tools": tools})
    if path == "/prompt-context":
        return httpx.Response(200, json={"text": f"permisos de {user}"})
    if path == "/tools/update_todo":
        body = json.loads(request.content)
        if body.get("todo_id") == 404:
            return httpx.Response(404, json={"error": {"code": "not_found", "message": "No existe"}})
        return httpx.Response(200, json={"result": {"id": body["todo_id"], "done": True}})
    if path == "/tools/get_projects":
        if user == GUEST:
            return httpx.Response(403, json={"error": {"code": "forbidden", "message": "sin permiso"}})
        return httpx.Response(200, json={"result": [{"id": 100, "name": "Casa"}]})
    return httpx.Response(404, json={"error": {"code": "unknown_tool", "message": "no existe"}})


def make_hub(services=None):
    return ServiceHub(services or {"tasks": "http://tasks"}, "test-token", transport=httpx.MockTransport(fake_services))


# --- OpenAI simulado --------------------------------------------------------------

def completion(content=None, tool_calls=None):
    return NS(usage=NS(prompt_tokens=10, completion_tokens=5),
              choices=[NS(message=NS(content=content, tool_calls=tool_calls))])


def tool_call(name, args="{}", id_="c1"):
    return NS(id=id_, function=NS(name=name, arguments=args))


class FakeLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []
        self.chat = NS(completions=NS(create=self._create))

    async def _create(self, **kwargs):
        self.requests.append(json.loads(json.dumps(kwargs, default=str)))
        return self.responses.pop(0)


def run(coro):
    return asyncio.run(coro)


# --- Tests -----------------------------------------------------------------------

def test_toolkit_prefixes_tools_and_collects_context():
    kit = run(make_hub().toolkit_for(ADMIN))
    assert [t["function"]["name"] for t in kit.tools] == ["tasks__get_projects"]
    assert kit.contexts == {"tasks": f"permisos de {ADMIN}"}
    assert kit.unavailable == []


def test_service_down_is_skipped():
    kit = run(make_hub({"tasks": "http://tasks", "finances": "http://down"}).toolkit_for(ADMIN))
    assert len(kit.tools) == 1 and kit.unavailable == ["finances"]
    assert "finances" in agent.build_system_prompt(kit.contexts, kit.unavailable)


def test_call_tool_result_and_errors():
    hub = make_hub()
    assert json.loads(run(hub.call_tool("tasks__get_projects", {}, ADMIN))) == [{"id": 100, "name": "Casa"}]
    assert json.loads(run(hub.call_tool("tasks__get_projects", {}, GUEST))) == {"error": "sin permiso"}
    assert "desconocida" in run(hub.call_tool("finances__x", {}, ADMIN))
    assert "desconocida" in run(hub.call_tool("sin_prefijo", {}, ADMIN))


def test_agent_loop_runs_tools_and_sums_usage():
    llm = FakeLLM([completion(tool_calls=[tool_call("tasks__get_projects")]), completion("Tienes Casa")])
    result = run(agent.run(llm, make_hub(), ADMIN, "¿qué proyectos tengo?"))
    assert result.reply == "Tienes Casa"
    assert result.tool_calls[0]["name"] == "tasks__get_projects"
    assert (result.prompt_tokens, result.completion_tokens) == (20, 10)
    # GPT-6 Luna solo acepta herramientas en Chat Completions sin razonar.
    assert all(r["reasoning_effort"] == "none" for r in llm.requests)
    system = llm.requests[0]["messages"][0]["content"]
    assert "## tasks\npermisos de 1" in system and "Fecha y hora actual" in system
    tool_msg = llm.requests[1]["messages"][-1]
    assert tool_msg["role"] == "tool" and "Casa" in tool_msg["content"]


def test_agent_bad_json_args_and_round_limit(monkeypatch):
    monkeypatch.setattr(config, "MAX_TOOL_ROUNDS", 2)
    loop = [completion(tool_calls=[tool_call("tasks__get_projects", "{no json")])] * 2
    llm = FakeLLM(loop)
    result = run(agent.run(llm, make_hub(), ADMIN, "x"))
    assert result.reply == agent.TOO_MANY_STEPS
    assert "inválidos" in result.tool_calls[0]["result"]


@pytest.fixture
def core(tmp_path):
    users_file = tmp_path / "users.json"
    users_file.write_text(json.dumps({"users": {ADMIN: {"name": "Adri", "role": "admin"},
                                                GUEST: {"name": "Invitado"}}}))
    sent = []

    async def send(chat_id, text, buttons=None):
        sent.append((chat_id, text) if buttons is None else (chat_id, text, buttons))

    c = BotCore(FakeLLM([]), make_hub(), BotUsers(users_file), InteractionStore(tmp_path / "bot.db"), send)
    c.sent = sent
    return c


def test_unknown_user_gets_no_access(core):
    assert run(core.handle_text("999", "hola")) == NO_ACCESS


def test_guest_message_notifies_admin_and_is_logged(core):
    core.llm.responses = [completion("hola")]
    assert run(core.handle_text(GUEST, "buenas")) == "hola"
    assert core.sent and core.sent[0][0] == ADMIN and "Invitado" in core.sent[0][1]
    row = core.store.recent(1)[0]
    assert (row["user_id"], row["reply"], row["prompt_tokens"]) == (GUEST, "hola", 10)


def test_admin_message_does_not_notify(core):
    core.llm.responses = [completion("ok")]
    run(core.handle_text(ADMIN, "x"))
    assert core.sent == []


def test_errors_are_reported_and_logged(core):
    core.llm.responses = []   # pop de lista vacía -> IndexError dentro del agente
    reply = run(core.handle_text(ADMIN, "x"))
    assert reply.startswith("⚠️") and core.store.recent(1)[0]["error"].startswith("IndexError")


def test_split_message():
    assert split_message("corto") == ["corto"]
    parts = split_message("a" * 5000 + "\n" + "b" * 10)
    assert all(len(p) <= 4096 for p in parts) and "".join(parts) == "a" * 5000 + "\n" + "b" * 10


def test_notify_endpoint(core):
    client = TestClient(build_app(core), raise_server_exceptions=False)
    h = {"X-Internal-Token": "test-token"}
    assert client.post("/notify", json={"user_id": ADMIN, "text": "hola"}).status_code == 401
    assert client.post("/notify", json={"user_id": ADMIN, "text": "hola"}, headers=h).json() == {"sent": True}
    assert core.sent[-1] == (ADMIN, "hola")
    assert client.post("/notify", json={"user_id": "999", "text": "x"}, headers=h).status_code == 404
    assert client.get("/api/interactions", headers=h).json() == {"interactions": []}


def test_date_references():
    from datetime import date

    refs = agent.date_references(date(2026, 12, 19))   # sábado
    assert "hoy: sábado 2026-12-19" in refs
    assert "la semana que viene: 2026-12-21 a 2026-12-27" in refs
    assert "esta semana: 2026-12-14 a 2026-12-20" in refs
    # Lunes: la semana que viene empieza 7 días después; fin de mes con año nuevo.
    assert "la semana que viene: 2027-01-04 a 2027-01-10" in agent.date_references(date(2026, 12, 28))
    assert "el resto de este mes: 2026-12-28 a 2026-12-31" in agent.date_references(date(2026, 12, 28))


def test_activity_metrics(tmp_path):
    store = InteractionStore(tmp_path / "a.db")
    store.log(user_id="1", kind="text", text="hola", reply="ok",
              tool_calls=[{"name": "tasks__get_tasks_due"}, {"name": "tasks__get_projects"}],
              prompt_tokens=1_000_000, completion_tokens=0)
    store.log(user_id="2", kind="voice", text="audio", error="Boom: algo")
    data = store.activity(days=7, tz_name="Europe/Madrid", price_in=0.14, price_out=0.55,
                          names={"1": "Adri", "2": "Mery"})
    assert len(data["days"]) == 7 and data["days"][-1]["date"] == data["to"]
    assert data["totals"] == {"messages": 2, "voice": 1, "errors": 1, "prompt_tokens": 1_000_000,
                              "completion_tokens": 0, "cost_eur": 0.14}
    assert {u["user"] for u in data["by_user"]} == {"Adri", "Mery"}
    assert data["top_tools"][0]["count"] == 1
    assert data["recent_errors"][0]["user"] == "Mery"


def test_notify_with_button_runs_tool_once(core):
    core.hub = make_hub({"todos": "http://todos"})
    client = TestClient(build_app(core), raise_server_exceptions=False)
    h = {"X-Internal-Token": "test-token"}
    body = {"user_id": ADMIN, "text": "⏰ Llamar", "buttons": [
        {"text": "✅ Hecho", "tool": "todos__update_todo", "args": {"todo_id": 7, "done": True},
         "done_text": "✅ ToDo marcado como hecho"}]}
    assert client.post("/notify", json=body, headers=h).json() == {"sent": True}
    chat, text, buttons = core.sent[-1]
    assert (chat, text) == (ADMIN, "⏰ Llamar") and buttons[0][0] == "✅ Hecho"
    data = buttons[0][1]
    assert data.startswith("a:") and len(data.encode()) <= 64      # límite de Telegram
    assert run(core.run_action(GUEST, data)) == (False, "Este botón no es tuyo.")
    assert run(core.run_action(ADMIN, data)) == (True, "✅ ToDo marcado como hecho")
    assert run(core.run_action(ADMIN, data)) == (False, "Ya estaba hecho.")
    assert run(core.run_action(ADMIN, "a:nada")) == (False, "Este botón ya no es válido.")
    assert core.store.recent(1)[0]["kind"] == "button"


def test_button_error_is_reported_and_can_retry(core):
    core.hub = make_hub({"todos": "http://todos"})
    run(core.notify(ADMIN, "x", [Button(text="✅ Hecho", tool="todos__update_todo", args={"todo_id": 404})]))
    data = core.sent[-1][2][0][1]
    ok, text = run(core.run_action(ADMIN, data))
    assert not ok and "No existe" in text
    assert core.store.get_action(data[2:])["used_at"] is None


def test_backup_channel_endpoints(core):
    import base64
    client = TestClient(build_app(core), raise_server_exceptions=False)
    h = {"X-Internal-Token": "test-token"}
    body = {"filename": "vbh-backup-2026-12-22.tar.gz.age", "content_b64": base64.b64encode(b"datos").decode(), "caption": "copia"}
    assert client.post("/backup/send", json=body).status_code == 401
    assert client.post("/backup/send", json=body, headers=h).status_code == 503       # sin canal configurado

    class FakeChannel:
        def __init__(self):
            self.files, self.deleted = [], []

        async def send_document(self, filename, data, caption):
            self.files.append((filename, data, caption))
            return 77

        async def delete(self, message_id):
            if message_id == 1:
                raise RuntimeError("message can't be deleted")
            self.deleted.append(message_id)

    core.channel = FakeChannel()
    assert client.post("/backup/send", json=body, headers=h).json() == {"message_id": 77}
    assert core.channel.files == [("vbh-backup-2026-12-22.tar.gz.age", b"datos", "copia")]
    assert client.post("/backup/send", json={**body, "filename": "../x"}, headers=h).status_code == 422
    assert client.post("/backup/send", json={**body, "content_b64": "%%%"}, headers=h).status_code == 422
    assert client.post("/backup/delete", json={"message_id": 77}, headers=h).json() == {"deleted": True}
    assert client.post("/backup/delete", json={"message_id": 1}, headers=h).json()["deleted"] is False


def test_other_buttons_stay_only_if_they_do_the_same(core):
    core.hub = make_hub({"todos": "http://todos"})
    greet = [Button(text=f"✅ {i}", tool="todos__update_todo", args={"todo_id": i, "done": True}) for i in (7, 8)]
    run(core.notify(ADMIN, "Hoy", [*greet, Button(text="👀 Visto", tool="todos__ack_reminder", args={"reminder_id": 1})]))
    first, second, other = (d for _, d in core.sent[-1][2])
    assert core.same_tool(second, first) and not core.same_tool(first, first) and not core.same_tool(other, first)
    assert run(core.run_action(ADMIN, first))[0]
    assert not core.same_tool(first, second)       # ya usado


def test_completing_an_urgent_reminder_leaves_one_message(core):
    core.hub = make_hub({"todos": "http://todos"})
    deleted, ids = [], iter(range(100, 200))

    async def send(chat_id, text, buttons=None):
        core.sent.append((chat_id, text, buttons))
        return [next(ids)]

    async def delete(chat_id, message_id):
        deleted.append(message_id)
        if message_id == 100:
            raise RuntimeError("message can't be deleted")     # uno que falla no impide borrar el resto

    core.send, core.delete = send, delete
    done = lambda i: [Button(text="✅ Hecho", tool="todos__update_todo", args={"todo_id": i, "done": True})]  # noqa: E731
    for _ in range(4):
        run(core.notify(ADMIN, "🚨 Llamar", done(7), "reminder:1"))             # 100 a 103
    run(core.notify(ADMIN, "🚨 Otro", done(404), "reminder:2"))                 # 104: otro aviso, no se toca
    run(core.notify(ADMIN, "🚨 Otro", done(404), "reminder:2"))                 # 105
    pressed = core.sent[2][2][0][1]
    assert run(core.run_action(ADMIN, pressed, 102))[0]
    assert deleted == [100, 101, 103]                                          # queda el pulsado
    assert run(core.tidy(ADMIN, "reminder:1")) == 0                            # el servicio lo pide después: nada

    assert not run(core.run_action(ADMIN, core.sent[4][2][0][1], 104))[0]      # si falla, siguen todos...
    assert deleted == [100, 101, 103]
    client = TestClient(build_app(core), raise_server_exceptions=False)
    r = client.post("/notify/tidy", json={"user_id": ADMIN, "group": "reminder:2"}, headers={"X-Internal-Token": "test-token"})
    assert r.json() == {"deleted": 1} and deleted[-1] == 104                    # ...y se pueden ordenar luego: el último
    assert client.post("/notify/tidy", json={"user_id": ADMIN, "group": "x"}).status_code == 401


def test_snooze_menu_and_pending_message(core):
    """El menú cambia los botones sin ejecutar nada; al aplazar, el mensaje queda pendiente de borrarse."""
    hub = make_hub({"todos": "http://todos"})
    calls = []

    async def call_tool(name, args, user_id):
        calls.append((name, args))
        return json.dumps({"button_text": "💤 Aplazado: hoy a las 11:00", "button_pending": True}
                          if "snooze" in name else {"ok": True})

    hub.call_tool = call_tool
    core.hub = hub
    deleted, ids = [], iter(range(100, 200))

    async def send(chat_id, text, buttons=None):
        core.sent.append((chat_id, text, buttons))
        return [next(ids)]

    async def delete(chat_id, message_id):
        deleted.append(message_id)

    core.send, core.delete = send, delete
    client = TestClient(build_app(core), raise_server_exceptions=False)
    h = {"X-Internal-Token": "test-token"}
    snooze = lambda label, m: {"text": label, "tool": "todos__snooze_reminder", "args": {"reminder_id": 1, "minutes": m}}  # noqa: E731
    body = {"user_id": ADMIN, "text": "🚨 Llamar", "group": "reminder:1", "buttons": [
        {"text": "✅ Hecho", "tool": "todos__update_todo", "args": {"todo_id": 7, "done": True}},
        {"text": "💤 Aplazar", "options": [snooze("30 min", 30), snooze("1 hora", 60)]}]}
    for _ in range(3):
        assert client.post("/notify", json=body, headers=h).status_code == 200         # 100 a 102
    assert client.post("/notify", json={**body, "buttons": [{"text": "x"}]}, headers=h).status_code == 422

    main = core.sent[1][2]
    menu = main[1][1]
    assert menu.startswith("m:") and len(menu.encode()) <= 64
    options = core.menu_keys(ADMIN, menu)
    assert [t for t, _ in options] == ["30 min", "1 hora", "← Volver"]
    assert core.menu_keys(ADMIN, options[-1][1]) == main and calls == []                # volver
    assert core.menu_keys(GUEST, menu) is None and core.menu_keys(ADMIN, "m:nada") is None

    assert run(core.run_action(ADMIN, options[1][1], 101)) == (True, "💤 Aplazado: hoy a las 11:00")
    assert calls == [("todos__snooze_reminder", {"reminder_id": 1, "minutes": 60})]
    assert core.keys_left(options, options[1][1]) == [] and deleted == [100, 102]
    # Vuelve a llegar y se completa: solo queda el que se completó.
    client.post("/notify", json=body, headers=h)                                        # 103
    assert run(core.run_action(ADMIN, core.sent[-1][2][0][1], 103))[0]
    assert deleted == [100, 102, 101]


def test_keyboard_layout():
    from app.main import _keyboard
    rows = lambda *d: [len(r) for r in _keyboard([(x, x) for x in d]).inline_keyboard]  # noqa: E731
    assert rows("a:1", "a:2") == [2] and rows("a:1", "a:2", "a:3") == [1, 1, 1]
    assert rows("a:1", "a:2", "m:3") == [2, 1] and rows("a:1", "a:2", "a:3", "a:4", "m:5") == [2, 2, 1]
