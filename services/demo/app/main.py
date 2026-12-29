"""Demostración: la plataforma entera con datos inventados, en un solo proceso.

Carga el código real de los servicios y de la web, cada uno con su base temporal, y sustituye solo lo que sale
fuera: Telegram, OpenAI, MeisterTask y el estado de la Pi. No necesita .env ni conoce ninguna clave.

- Se enciende al pedirla (vbh-demo.socket) y se apaga tras IDLE_S sin uso: el resto del tiempo no gasta memoria.
- /api/...       lo mismo que la web de verdad; la web reenvía aquí las sesiones de demostración.
- /demo/reset    empieza de cero: el proceso se sustituye por uno nuevo, sin perder el puerto.
- /svc, /meister internas: los servicios se hablan entre ellos por aquí.
"""

import asyncio
import json
import logging
import os
import random
import secrets
import signal
import socket
import sys
import time
from contextlib import AsyncExitStack, asynccontextmanager

import uvicorn
from fastapi import FastAPI

from . import fake_bot, meister, runtime, seed_archive, seed_finances, seed_system, seed_todos

logger = logging.getLogger("demo")
PORT = int(os.environ.get("VBH_DEMO_PORT", "8105"))
IDLE_S = float(os.environ.get("VBH_DEMO_IDLE_S", "1800"))
SD_STEP_S = 12                  # lo que dura cada paso de la imagen de la SD (de verdad son muchos minutos)


class State:
    def __init__(self):
        self.boot = secrets.token_hex(8)
        self.day = time.strftime("%Y-%m-%d")
        self.last_use = time.monotonic()
        self.changed = False
        self.restart = False
        self.server: uvicorn.Server | None = None

    @property
    def fresh(self) -> bool:
        """Sin cambios y con las fechas contadas desde hoy: no hace falta empezar de cero."""
        return not self.changed and self.day == time.strftime("%Y-%m-%d")

    def stop(self) -> None:
        if self.server:
            self.server.should_exit = True


class Usage:
    """Apunta cuándo se usó por última vez y si alguien ha cambiado algo. Lo interno (/svc) no cuenta."""

    def __init__(self, app, state: State):
        self.app, self.state = app, state

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/api/"):
            self.state.last_use = time.monotonic()
            self.state.changed |= scope["method"] != "GET"
        await self.app(scope, receive, send)


async def _watch_idle(state: State) -> None:
    state.last_use = time.monotonic()       # lo que tarda en arrancar no cuenta
    while time.monotonic() - state.last_use < IDLE_S:
        await asyncio.sleep(min(30, IDLE_S / 4))
    logger.info("Sin uso: la demostración se apaga")
    state.stop()


async def _network(store, module) -> None:
    """Sigue midiendo una conexión inventada, una vez por minuto."""
    rng = random.Random()
    while True:
        at, net, net_loss, router, router_loss = module.sample(int(time.time()), rng)
        await asyncio.to_thread(store.add, at, (net, net_loss), (router, router_loss))
        await asyncio.sleep(60)


async def _sd_image(config, sdimage) -> None:
    """Hace de la tarea que prepara la imagen de la SD: pasa por sus fases y deja un fichero vacío."""
    request = config.SDIMAGE_DIR / "request"
    while True:
        await asyncio.sleep(1)
        if not request.exists():
            continue
        started = int(time.time())
        await asyncio.sleep(2)
        request.unlink(missing_ok=True)
        for stage in sdimage.RUNNING:
            config.SDIMAGE_STATUS.write_text(json.dumps({"stage": stage, "error": None, "started": started, "at": int(time.time())}))
            await asyncio.sleep(SD_STEP_S)
        with (config.SDIMAGE_DIR / "image.part").open("wb") as f:
            f.truncate(2_650_000_000)                   # no ocupa nada: es un fichero hueco
        (config.SDIMAGE_DIR / "part.json").write_text(json.dumps({"sha256": "0" * 64, "bytes": 2_650_000_000}))
        sdimage.finish(9_500_000_000)
        config.SDIMAGE_STATUS.write_text(json.dumps({"stage": "done", "error": None, "started": started, "at": int(time.time())}))


def build(state: State) -> FastAPI:
    """Crea los datos y monta los servicios. runtime.prepare ya tiene que estar hecho."""
    for step in (seed_system.seed_tasks, seed_finances.seed, seed_todos.seed, seed_archive.seed, seed_system.seed_bot,
                 seed_system.seed_backups, seed_system.seed_web):
        step()

    services = {n: runtime.load(f"services/{n}", "main").app for n in ("tasks", "finances", "todos", "archive", "backups")}
    gateway, system, network = (runtime.load("web/gateway", m) for m in ("main", "system", "network"))
    backups_config, sdimage = (runtime.load("services/backups", m) for m in ("config", "sdimage"))
    system.snapshot = seed_system.pi_snapshot
    gateway._rss_mb = lambda: 47.2
    sdimage._unit_active = lambda: True                 # no se pregunta a systemd por la imagen de verdad
    # La sesión la comprueba la web de verdad antes de reenviar aquí.
    gateway.app.dependency_overrides[gateway.require_session] = lambda: None

    @asynccontextmanager
    async def lifespan(_app):
        async with AsyncExitStack() as stack:
            for app in (*services.values(), gateway.app):   # Starlette no arranca solo las apps montadas
                await stack.enter_async_context(app.router.lifespan_context(app))
            jobs = [asyncio.create_task(job) for job in (
                _watch_idle(state), _network(gateway.app.state.network, seed_system), _sd_image(backups_config, sdimage))]
            yield
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)

    app = FastAPI(title="demo", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.get("/demo/status")
    async def status() -> dict:
        return {"boot": state.boot, "fresh": state.fresh}

    @app.post("/demo/reset")
    async def reset() -> dict:
        ready = state.fresh
        state.last_use = time.monotonic()
        if not ready:
            state.restart = True
            asyncio.get_running_loop().call_later(.1, state.stop)
        return {"ready": ready, "boot": state.boot}

    @app.get("/svc/{name}/health")
    async def health(name: str) -> dict:
        return seed_system.health(name)

    app.include_router(fake_bot.build_router(), prefix="/svc/bot")
    app.include_router(meister.build_router(), prefix="/meister")
    for name, service in services.items():
        app.mount(f"/svc/{name}", service)
    app.mount("/", gateway.app)
    app.add_middleware(Usage, state=state)
    return app


def _listen() -> socket.socket:
    """El puerto que abre systemd (vbh-demo.socket), el heredado al empezar de cero o uno propio en desarrollo."""
    if os.environ.get("LISTEN_FDS") and os.environ.get("LISTEN_PID") == str(os.getpid()):
        return socket.socket(fileno=3)
    if fd := os.environ.get("VBH_DEMO_FD"):
        return socket.socket(fileno=int(fd))
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", PORT))
    sock.listen(128)
    os.environ["VBH_DEMO_FD"] = str(sock.fileno())
    return sock


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    began = time.monotonic()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))   # al pararla también se borra la carpeta temporal
    sock = _listen()
    sock.set_inheritable(True)
    runtime.prepare(sock.getsockname()[1])
    state = State()
    try:
        app = build(state)
        logger.info("Demostración lista en %.1f s", time.monotonic() - began)
        state.server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning", timeout_graceful_shutdown=2))
        state.server.run(sockets=[sock.dup()])          # uvicorn cierra el suyo; el original sigue abierto
    finally:
        runtime.clean()
    if state.restart:
        os.execv(sys.executable, [sys.executable, "-m", "app.main"])


if __name__ == "__main__":
    main()
