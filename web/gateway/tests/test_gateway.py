import os
import tempfile
from pathlib import Path

import httpx
import pytest

_spa = Path(tempfile.mkdtemp())
(_spa / "assets").mkdir()
(_spa / "index.html").write_text("<html>spa</html>")
(_spa / "assets" / "app.js").write_text("console.log(1)")

from app.auth import hash_password  # noqa: E402

os.environ.update({
    "INTERNAL_TOKEN": "test-token",
    "WEB_PASSWORD_HASH": hash_password("correcta-123"),
    "WEB_SESSION_SECRET": "secreto",
    "WEB_USER_ID": "42",
    "SERVICES": "tasks=http://tasks.test,finances=http://finances.test,bot=http://bot.test",
    "WEB_SPA_DIR": str(_spa),
    "WEB_APPEARANCE_FILE": str(_spa / "appearance.json"),
    "WEB_LOGIN_MAX_FAILURES": "3",
    "WEB_WATCHDOG_FILE": str(_spa / "watchdog.json"),
    "WEB_WATCHDOG": "0",
    "WEB_NETWORK_DB": str(_spa / "network.db"),
    "WEB_BOOTS_FILE": str(_spa / "boots.json"),
    "WEB_NETWORK_HOST": "",
})

import importlib  # noqa: E402

from app import auth, config  # noqa: E402

importlib.reload(config)
from fastapi.testclient import TestClient  # noqa: E402

from app import main  # noqa: E402

CALLS: list[httpx.Request] = []
RealClient = httpx.AsyncClient


def fake_upstream(request: httpx.Request) -> httpx.Response:
    CALLS.append(request)
    if request.url.path == "/health":
        return httpx.Response(200, json={"service": request.url.host.split(".")[0], "rss_mb": 50})
    return httpx.Response(200, json={"path": request.url.path, "query": str(request.url.query, "ascii")})


@pytest.fixture
def client(monkeypatch):
    CALLS.clear()
    auth.limiter._failures.clear()
    real = httpx.AsyncClient

    monkeypatch.setattr(main.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(fake_upstream), **kw))
    with TestClient(main.app) as c:
        yield c


def login(client, password="correcta-123"):
    return client.post("/auth/login", json={"password": password})


def test_password_hash_roundtrip():
    stored = hash_password("abc12345")
    assert auth.verify_password("abc12345", stored)
    assert not auth.verify_password("otra", stored)
    assert not auth.verify_password("abc12345", "basura")


def test_api_requires_session(client):
    assert client.get("/api/system").status_code == 401
    assert client.get("/api/tasks/dashboard").status_code == 401
    assert client.get("/auth/me").json() == {"authenticated": False}


def test_login_sets_httponly_cookie(client):
    r = login(client)
    assert r.status_code == 200
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Max-Age=2592000" in cookie
    assert "Secure" not in cookie  # http en la LAN
    assert client.get("/auth/me").json() == {"authenticated": True}


def test_wrong_password_and_lockout(client):
    for _ in range(3):
        assert login(client, "mal").status_code == 401
    r = login(client)  # bloqueada aunque ahora sea la correcta
    assert r.status_code == 429 and r.json()["error"]["code"] == "locked"


def test_tampered_or_expired_cookie_rejected(client):
    value, _ = auth.new_session()
    expires, sig = value.split(".")
    assert auth.valid_session(value)
    assert not auth.valid_session(f"{int(expires) + 1}.{sig}")
    assert not auth.valid_session(f"1.{auth._signature(1)}")
    assert not auth.valid_session("nada")


def test_proxy_adds_internal_headers(client):
    login(client)
    r = client.get("/api/tasks/dashboard?days=7")
    assert r.status_code == 200
    assert r.json() == {"path": "/api/dashboard", "query": "days=7"}
    sent = CALLS[-1]
    assert sent.headers["X-Internal-Token"] == "test-token"
    assert sent.headers["X-User-Id"] == "42"


def test_proxy_keeps_repeated_params(client):
    login(client)
    r = client.get("/api/tasks/lista?tag=casa&tag=compras&match=all")
    assert r.json()["query"] == "tag=casa&tag=compras&match=all"


def test_proxy_is_read_only(client):
    login(client)
    headers = {"X-Requested-With": "vbh"}
    assert client.post("/api/tasks/dashboard", headers=headers).status_code == 405
    assert client.post("/api/tasks/daily-summary/send", headers=headers).status_code == 200
    # La app de gastos sí puede escribir movimientos, pero nada más de finanzas.
    assert client.post("/api/finances/transactions", headers=headers, json={}).status_code == 200
    assert client.post("/api/finances/summary", headers=headers).status_code == 405
    # Sin la cabecera anti-CSRF, ni siquiera el POST permitido pasa.
    assert client.post("/api/tasks/daily-summary/send").status_code == 403
    assert client.get("/api/otro/x").status_code == 404


def test_system_reports_services(client):
    login(client)
    data = client.get("/api/system").json()
    names = [s["name"] for s in data["services"]]
    assert names == ["web", "tasks", "finances", "bot"]
    assert all(s["ok"] for s in data["services"])
    assert "memory_mb" in data["pi"]


def test_spa_fallback_and_assets(client):
    assert client.get("/").text == "<html>spa</html>"
    assert client.get("/tareas").text == "<html>spa</html>"
    r = client.get("/assets/app.js")
    assert r.text == "console.log(1)" and "immutable" in r.headers["cache-control"]
    assert client.get("/../../etc/passwd").text == "<html>spa</html>"


def test_appearance_roundtrip_and_validation(client):
    headers = {"X-Requested-With": "vbh"}
    assert client.get("/api/appearance").status_code == 401
    login(client)
    assert client.get("/api/appearance").json()["web"]["preset"] == "pantone"
    body = {"web": {"preset": "classic", "sections": {"todos": "#05C3DE"}},
            "money": {"preset": "pantone", "colors": {"primary": "#685bc7"}},
            "categories": {"groceries": "#f08ab4"}}
    saved = client.post("/api/appearance", headers=headers, json=body)
    assert saved.status_code == 200 and saved.json()["web"]["sections"] == {"todos": "#05c3de"}
    assert client.get("/api/appearance").json()["money"]["colors"] == {"primary": "#685bc7"}
    # Claves, colores y estilos desconocidos se rechazan; sin cabecera anti-CSRF tampoco pasa.
    for bad in ({"web": {"sections": {"otra": "#000000"}}}, {"money": {"colors": {"primary": "rojo"}}},
                {"web": {"preset": "neon"}}, {"categories": {"../x": "#000000"}}, []):
        assert client.post("/api/appearance", headers=headers, json=bad).status_code == 422
    assert client.post("/api/appearance", json=body).status_code == 403


def test_appearance_layout(client):
    headers = {"X-Requested-With": "vbh"}
    login(client)
    layout = client.get("/api/appearance").json()["layout"]
    assert layout["mode"] == "auto" and layout["hidden_menu"] == ["gastos"] and layout["order"][0] == "todos"
    saved = client.post("/api/appearance", headers=headers, json={"layout": {
        "mode": "dark", "order": ["finanzas", "todos"], "hidden_home": ["bot"], "day": False}}).json()["layout"]
    assert saved["mode"] == "dark" and saved["order"][:3] == ["finanzas", "todos", "gastos"] and len(saved["order"]) == 6
    assert saved["hidden_home"] == ["bot"] and saved["day"] is False
    for bad in ({"layout": {"mode": "sepia"}}, {"layout": {"order": ["otra"]}}, {"layout": {"hidden_menu": "bot"}}):
        assert client.post("/api/appearance", headers=headers, json=bad).status_code == 422


def test_watchdog_settings_api(client):
    headers = {"X-Requested-With": "vbh"}
    assert client.get("/api/watchdog").status_code == 401
    login(client)
    r = client.get("/api/watchdog").json()
    assert r["settings"]["temperature"]["max_c"] == 75 and r["active"] == []
    r = client.post("/api/watchdog", headers=headers, json={"temperature": {"max_c": 70}, "bot_cost": {"enabled": False}}).json()
    assert r["settings"]["temperature"]["max_c"] == 70 and r["settings"]["bot_cost"]["enabled"] is False
    for bad in ({"temperature": {"max_c": 200}}, {"disk": {"otra": 1}}, {"nada": {}}, {"memory": {"min_available_pct": "x"}}):
        assert client.post("/api/watchdog", headers=headers, json=bad).status_code == 422
    assert client.post("/api/watchdog/test", headers=headers).json() == {"sent": True}
    assert CALLS[-1].url.path == "/notify" and b'"user_id":"42"' in CALLS[-1].content.replace(b" ", b"")


def test_watchdog_alerts_once_and_on_recovery(monkeypatch):
    import asyncio

    from app import watchdog
    up = {"tasks": True, "bot": True}
    sent = []

    def upstream(request):
        if request.url.path == "/health":
            return httpx.Response(200 if up.get(request.url.host.split(".")[0], True) else 503, json={})
        return httpx.Response(200, json={"days": [{"date": "2000-01-01", "cost_eur": 99}]})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as http:
            async def send(text):
                sent.append(text)
            w = watchdog.Watchdog(http, send=send)
            w.last_cost_check = 1e18                       # sin coste en esta prueba
            ok = {"temperature_c": 60, "memory_mb": {"total": 1000, "available": 500}, "disk_gb": {"total": 100, "used": 50, "free": 50}}
            up["tasks"] = False
            await w.check(now=0, pi=ok)                    # recién caído: aún no avisa
            await w.check(now=60, pi=ok)
            assert sent == []
            await w.check(now=130, pi=ok)
            await w.check(now=160, pi=ok)                  # solo un aviso
            assert sent == ["🔴 tasks no responde desde hace 2 min."]
            up["tasks"] = True
            await w.check(now=400, pi=ok)
            assert sent[-1] == "🟢 tasks vuelve a responder (estuvo caído unos 7 min)."
            hot = {**ok, "temperature_c": 80, "disk_gb": {"total": 100, "used": 95, "free": 5},
                   "memory_mb": {"total": 1000, "available": 50}}
            await w.check(now=500, pi=hot)
            await w.check(now=530, pi=hot)
            assert len(sent) == 5 and "80 °C" in sent[2] and "95 %" in sent[3] and "50 MB" in sent[4]
            await w.check(now=560, pi={**hot, "temperature_c": 73})     # dentro del margen: sin aviso
            assert len(sent) == 5
            await w.check(now=590, pi=ok)
            assert len(sent) == 8 and sent[-3] == "🌡️ La Pi ha vuelto a 60 °C."
            assert w.status()["active"] == []

    asyncio.run(scenario())


def test_watchdog_backups(monkeypatch):
    import asyncio
    from datetime import datetime, timedelta

    from app import config as cfg
    from app import watchdog
    monkeypatch.setitem(cfg.SERVICES, "backups", "http://backups.test")
    st = {"last": {"ok": True}, "last_ok_at": datetime.now().astimezone().isoformat()}
    sent = []

    def upstream(request):
        if request.url.path == "/api/status":
            return httpx.Response(200, json=st)
        return httpx.Response(200, json={})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as http:
            async def send(text):
                sent.append(text)
            w = watchdog.Watchdog(http, send=send)
            w.last_cost_check = 1e18
            ok = {"temperature_c": 50}
            now = datetime.now().timestamp()
            await w.check(now=now, pi=ok)
            assert sent == []
            st["last"] = {"ok": False, "error": "disco lleno"}
            st["last_ok_at"] = (datetime.now().astimezone() - timedelta(hours=30)).isoformat()
            await w.check(now=now, pi=ok)
            await w.check(now=now, pi=ok)
            assert sent == ["❌ La copia de seguridad ha fallado: disco lleno"] or len(sent) == 2
            assert any(t.startswith("⏰ No hay copia de seguridad buena") for t in sent) and len(sent) == 2
            st["last"] = {"ok": True}
            st["last_ok_at"] = datetime.now().astimezone().isoformat()
            await w.check(now=now, pi=ok)
            assert len(sent) == 4 and set(w.status()["active"]) == set()

    asyncio.run(scenario())


def test_network_parsing(tmp_path):
    from app import network
    good = "5 packets transmitted, 5 received, 0% packet loss, time 804ms\nrtt min/avg/max/mdev = 15.680/21.660/26.909/4.145 ms"
    assert network.parse_ping(good) == (21.7, 0)
    assert network.parse_ping("5 packets transmitted, 0 received, 100% packet loss, time 4000ms") == (None, 100)
    assert network.parse_ping("") == (None, 100)
    route = tmp_path / "route"
    route.write_text("Iface\tDestination\tGateway\tFlags\nwlan0\t00000000\t0101A8C0\t0003\n")
    assert network.router_ip(str(route)) == "192.168.1.1"


def test_network_history(tmp_path):
    from app import network
    store = network.Store(tmp_path / "n.db")
    now = 1_800_000_000
    for m in range(60, 0, -1):
        at = now - m * 60
        if 40 <= m < 43:
            store.add(at, (None, 100), (None, 100))          # 3 min sin nada: la wifi
        elif m == 20:
            store.add(at, (None, 100), (4.0, 0))             # responde el router: la operadora
        elif not 5 < m < 12:                                 # la Pi, apagada unos minutos
            store.add(at, (20.0, 0), (4.0, 0))
    r = network.history(store, 24, now)
    assert [(c["minutes"], c["cause"]) for c in r["cuts"]] == [(1, "internet"), (3, "wifi")]
    assert r["minutes"] == 54 and r["up_pct"] == 92.59 and r["net_ms"] == 20.0 and r["cuts_total"] == 2
    assert len(r["points"]) == 288 and r["points"][0]["net_ms"] is None and r["points"][0]["loss"] is None
    assert sum(p["cut"] for p in r["points"]) == 4
    hour = network.history(store, 1, now)["points"]
    assert len(hour) == 60 and sum(p["cut"] for p in hour) == 4
    assert sum(p["net_ms"] is None for p in hour) == 4 + 6 + 1       # cortes, la Pi apagada y el minuto en curso
    assert len(network.history(store, 6, now)["points"]) == 180
    assert len(network.history(store, 12, now)["points"]) == 240
    store.close()


def test_network_api(client):
    assert client.get("/api/network").status_code == 401
    login(client)
    assert client.get("/api/network?hours=168").json()["step_minutes"] == 30
    assert client.get("/api/network?hours=5").status_code == 422


def test_reboots(tmp_path, monkeypatch):
    import asyncio
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app import boots, config
    monkeypatch.setattr(config, "BOOTS_FILE", tmp_path / "boots.json")
    at = lambda h, m: int(datetime(2026, 12, 24, h, m, tzinfo=ZoneInfo("Europe/Madrid")).timestamp())  # noqa: E731
    sent = []

    async def send(text):
        sent.append(text)

    async def broken(text):
        raise RuntimeError("el bot aún no responde")

    boots.started(None, "a")                                 # la primera vez no hay con qué comparar
    assert boots.history()["events"] == []
    monkeypatch.setattr(boots.time, "time", lambda: at(2, 0))
    boots.stopping()
    boots.started(at(2, 0), "a")                             # un despliegue: mismo arranque
    assert boots.history()["events"] == []

    boots.started(at(3, 12), "b")                            # corte de luz
    try:
        asyncio.run(boots.settle(broken, True, at(3, 42), 120))
    except RuntimeError:
        pass
    asyncio.run(boots.settle(send, True, at(3, 43), 180))
    asyncio.run(boots.settle(send, True, at(3, 44), 240))
    assert sent == ["⚡ La Raspberry se apagó de golpe a las 03:12, más o menos, y ha vuelto a las 03:40 "
                    "(28 min apagada). Puede haber sido un corte de luz, el cargador o un bloqueo."]

    monkeypatch.setattr(boots.time, "time", lambda: at(5, 0))
    boots.stopping()                                         # reinicio ordenado
    boots.started(at(4, 59), "c")
    asyncio.run(boots.settle(send, True, at(5, 2), 60))
    assert sent[1:] == ["🔄 La Raspberry se apagó con normalidad a las 05:00 y ha vuelto a las 05:01 (1 min apagada)."]

    boots.started(at(6, 0), "d")                             # con el aviso apagado se registra igual
    asyncio.run(boots.settle(send, False, at(6, 5), 60))
    assert len(sent) == 2
    assert [(e["sudden"], e["on"] is not None) for e in boots.history()["events"]] == [(True, True), (False, True), (True, True)]
    h = boots.history(1)
    assert len(h["events"]) == 1 and h["month"] == h["total"] == {"all": 3, "sudden": 2}
    monkeypatch.setattr(boots.time, "time", lambda: at(5, 30) + 30 * 86400)     # solo el de las 06:00 sigue en el mes
    h = boots.history()
    assert h["month"] == {"all": 1, "sudden": 1} and h["total"] == {"all": 3, "sudden": 2}
    config.BOOTS_FILE.write_text("{roto")                    # un fichero dañado no impide arrancar
    boots.started(None, "e")
    assert boots.history()["events"] == []


def test_reboot_waits_for_the_clock(tmp_path, monkeypatch):
    import asyncio
    from app import boots, config
    monkeypatch.setattr(config, "BOOTS_FILE", tmp_path / "boots.json")
    monkeypatch.setattr(boots, "CLOCK_OK", tmp_path / "synchronized")
    monkeypatch.setattr(boots, "RETRY_S", 0.01)
    boots.started(None, "a")
    boots.started(1000, "b")
    sent = []

    async def go():
        async def send(text):
            sent.append(text)
        task = asyncio.create_task(boots.run(send, lambda: True))
        await asyncio.sleep(0.05)
        assert sent == []
        boots.CLOCK_OK.touch()
        await asyncio.wait_for(task, 2)
    asyncio.run(go())
    assert len(sent) == 1


# --- Demostración ---------------------------------------------------------------------------------


@pytest.fixture
def demo_client(client, monkeypatch):
    """Sesión de demostración abierta. La demostración simulada se reinicia: cambia de `boot` tras el reset."""
    boots = iter(["a", "a", "b"])

    async def upstream(request: httpx.Request) -> httpx.Response:
        CALLS.append(request)
        if request.url.path == "/demo/reset":
            return httpx.Response(200, json={"ready": False, "boot": "a"})
        if request.url.path == "/demo/status":
            return httpx.Response(200, json={"boot": next(boots)})
        return httpx.Response(200, json={"host": request.url.host, "path": request.url.path})
    monkeypatch.setattr("app.demo.POLL_S", 0)
    monkeypatch.setattr(config, "DEMO_URL", "http://demo.test")
    login(client)
    client.app.state.http = RealClient(transport=httpx.MockTransport(upstream))
    CALLS.clear()
    assert client.post("/auth/demo", headers={"X-Requested-With": "vbh"}).status_code == 200
    return client


def test_demo_needs_a_real_session(client):
    headers = {"X-Requested-With": "vbh"}
    assert client.post("/auth/demo", headers=headers).status_code == 401
    login(client)
    assert client.post("/auth/demo").status_code == 403         # sin la cabecera anti-CSRF
    assert not CALLS


def test_demo_replaces_the_session(demo_client):
    assert [c.url.path for c in CALLS] == ["/demo/reset", "/demo/status", "/demo/status", "/demo/status"]
    assert auth.COOKIE_NAME not in demo_client.cookies and auth.DEMO_COOKIE_NAME in demo_client.cookies
    assert demo_client.get("/auth/me").json() == {"authenticated": True, "demo": True}


def test_demo_never_reaches_real_data(demo_client):
    CALLS.clear()
    headers = {"X-Requested-With": "vbh"}
    before = config.APPEARANCE_FILE.read_text() if config.APPEARANCE_FILE.exists() else None
    for path in ("system", "network", "watchdog", "appearance", "finances/dashboard", "bot/activity", "otro/x"):
        assert demo_client.get(f"/api/{path}").json()["host"] == "demo.test", path
    for path in ("appearance", "watchdog", "watchdog/test", "finances/transactions", "backups/run"):
        assert demo_client.post(f"/api/{path}", headers=headers, json={}).json()["host"] == "demo.test", path
    assert {c.url.host for c in CALLS} == {"demo.test"}
    for sent in CALLS:                                          # ni el token, ni el usuario, ni la cookie
        assert not {"x-internal-token", "x-user-id", "cookie"} & set(sent.headers)
    assert (config.APPEARANCE_FILE.read_text() if config.APPEARANCE_FILE.exists() else None) == before
    assert demo_client.post("/api/finances/transactions", json={}).status_code == 403


def test_demo_cookie_is_not_a_session(client):
    value, max_age = auth.new_demo()
    assert max_age == 12 * 3600
    assert auth.valid_demo(value) and not auth.valid_session(value)
    assert not auth.valid_demo(auth.new_session()[0])
    client.cookies.set(auth.COOKIE_NAME, value)                 # puesta a mano en el sitio de la de verdad
    assert client.get("/api/system").status_code == 401


def test_demo_wins_over_a_real_session(demo_client):
    demo_client.cookies.set(auth.COOKIE_NAME, auth.new_session()[0])
    assert demo_client.get("/api/system").json()["host"] == "demo.test"
    assert demo_client.post("/auth/demo", headers={"X-Requested-With": "vbh"}).status_code == 401


def test_leaving_the_demo_asks_for_the_password(demo_client):
    demo_client.post("/auth/logout")
    assert demo_client.get("/auth/me").json() == {"authenticated": False}
    assert demo_client.get("/api/system").status_code == 401
    login(demo_client)
    assert demo_client.get("/auth/me").json() == {"authenticated": True}


def test_demo_unavailable_keeps_the_session(client, monkeypatch):
    def down(request):
        raise httpx.ConnectError("no")
    login(client)
    client.app.state.http = RealClient(transport=httpx.MockTransport(down))
    r = client.post("/auth/demo", headers={"X-Requested-With": "vbh"})
    assert r.status_code == 502 and r.json()["error"]["code"] == "demo_unavailable"
    assert client.get("/auth/me").json() == {"authenticated": True}
