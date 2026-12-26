"""web-svc: puerta de entrada de la web.

- /auth/*: login con contraseña, logout, estado de la sesión y paso a la demostración (demo.py).
- /api/system: estado de la Pi y /health de cada servicio.
- /api/appearance: los colores elegidos en Ajustes (GET y POST), guardados en un JSON junto al gateway.
- /api/network: historial de la conexión de la Pi (respuesta de internet y del router, y cortes).
- /api/watchdog: la vigilancia de la Pi (avisos por Telegram) y sus umbrales (Ajustes > Sistema).
- /api/<servicio>/<ruta>: reenvía al /api/<ruta> del servicio con el token interno y el usuario de la
  web. Solo GET, salvo los POST de config.ALLOWED_POSTS (solo lectura, salvo la app de gastos).
- Todo lo demás: la SPA compilada (index.html para las rutas del cliente).

A diferencia de los servicios, esta app sí escucha fuera de localhost; por eso no usa create_service
(que exige el token interno) y protege /api con la cookie de sesión.
"""

import asyncio
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from svc_common import INTERNAL_TOKEN_HEADER, USER_ID_HEADER, ServiceError
from svc_common.app import _rss_mb
from svc_common.errors import error_response, install_error_handlers

from . import appearance, auth, boots, config, demo, network, system, watchdog

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)  # sin una línea por petición reenviada

VERSION = "0.1.0"
CSRF_HEADER = "X-Requested-With"


def check_config() -> list[str]:
    missing = [name for name, value in {
        "WEB_PASSWORD_HASH": config.PASSWORD_HASH, "WEB_SESSION_SECRET": config.SESSION_SECRET,
        "WEB_USER_ID": config.USER_ID, "INTERNAL_TOKEN": config.INTERNAL_TOKEN,
    }.items() if not value]
    return missing


@asynccontextmanager
async def lifespan(app: FastAPI):
    missing = check_config()
    if missing:
        raise RuntimeError(f"Falta configuración de web-svc: {', '.join(missing)}")
    app.state.http = httpx.AsyncClient(timeout=config.SERVICE_TIMEOUT_S)
    app.state.watchdog = watchdog.Watchdog(app.state.http)
    app.state.network = network.Store(config.NETWORK_DB)
    # Antes de empezar a medir: la última medida guardada dice hasta cuándo estuvo encendida.
    try:
        boots.started(app.state.network.last_at())
    except OSError:
        logger.exception("[Reinicios] no se pudo guardar el arranque")
    tasks = []
    if config.WATCHDOG:
        tasks.append(asyncio.create_task(app.state.watchdog.run()))
        tasks.append(asyncio.create_task(boots.run(app.state.watchdog.send,
                                                   lambda: watchdog.get()["reboots"]["enabled"])))
    if config.NETWORK_HOST:
        tasks.append(asyncio.create_task(network.run(app.state.network)))
    yield
    try:
        boots.stopping()
    except OSError:
        logger.exception("[Reinicios] no se pudo guardar el cierre")
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)    # que nadie escriba ya en el SQLite
    app.state.network.close()
    await app.state.http.aclose()


app = FastAPI(title="web", version=VERSION, docs_url=None, redoc_url=None, openapi_url=None,
              lifespan=lifespan)
install_error_handlers(app)


# ---------------------------------------------------------------------------
# Sesión
# ---------------------------------------------------------------------------


def client_ip(request: Request) -> str:
    host = request.client.host if request.client else "?"
    # Detrás de `tailscale serve` las peticiones llegan desde localhost con X-Forwarded-For.
    if host in {"127.0.0.1", "::1"} and (forwarded := request.headers.get("x-forwarded-for")):
        return forwarded.split(",")[0].strip()
    return host


def is_https(request: Request) -> bool:
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"


@app.middleware("http")
async def demo_only(request: Request, call_next) -> Response:
    """Con la cookie de demostración, /api entero va a la demostración: ninguna ruta de verdad llega a ejecutarse."""
    if request.url.path.startswith("/api/") and demo.active(request):
        if request.method != "GET" and request.headers.get(CSRF_HEADER) != "vbh":
            return error_response(403, "csrf", "Falta la cabecera X-Requested-With")
        return await demo.forward(request.app.state.http, request)
    return await call_next(request)


def require_session(request: Request) -> None:
    # Con las dos cookies a la vez manda la de demostración: ante la duda, no se enseña nada real.
    if demo.active(request) or not auth.valid_session(request.cookies.get(auth.COOKIE_NAME)):
        raise ServiceError("unauthorized", "Inicia sesión", 401)
    # Defensa CSRF además de SameSite=Strict: un formulario de otra web no puede añadir cabeceras.
    if request.method != "GET" and request.headers.get(CSRF_HEADER) != "vbh":
        raise ServiceError("csrf", "Falta la cabecera X-Requested-With", 403)


class Login(BaseModel):
    password: str


@app.post("/auth/login")
async def login(body: Login, request: Request) -> Response:
    ip = client_ip(request)
    if wait := auth.limiter.locked_for(ip):
        raise ServiceError("locked", f"Demasiados intentos. Prueba en {wait // 60 + 1} min.", 429)
    if not await run_in_threadpool(auth.verify_password, body.password):
        auth.limiter.failed(ip)
        logger.warning("Login fallido desde %s", ip)
        await asyncio.sleep(0.5)
        raise ServiceError("bad_password", "Contraseña incorrecta", 401)
    auth.limiter.succeeded(ip)
    value, max_age = auth.new_session()
    response = JSONResponse({"ok": True})
    response.set_cookie(auth.COOKIE_NAME, value, max_age=max_age, httponly=True, samesite="strict",
                        secure=is_https(request), path="/")
    response.delete_cookie(auth.DEMO_COOKIE_NAME, path="/")
    logger.info("Login correcto desde %s", ip)
    return response


@app.post("/auth/demo", dependencies=[Depends(require_session)])
async def enter_demo(request: Request) -> Response:
    """Cambia la sesión de este dispositivo por una de demostración, con los datos inventados del principio."""
    await demo.start(request.app.state.http)
    value, max_age = auth.new_demo()
    response = JSONResponse({"ok": True})
    response.set_cookie(auth.DEMO_COOKIE_NAME, value, max_age=max_age, httponly=True, samesite="strict",
                        secure=is_https(request), path="/")
    response.delete_cookie(auth.COOKIE_NAME, path="/")
    logger.info("Demostración abierta desde %s", client_ip(request))
    return response


@app.post("/auth/logout")
async def logout() -> Response:
    response = JSONResponse({"ok": True})
    response.delete_cookie(auth.COOKIE_NAME, path="/")
    response.delete_cookie(auth.DEMO_COOKIE_NAME, path="/")
    return response


@app.get("/auth/me")
async def me(request: Request) -> dict:
    if demo.active(request):
        return {"authenticated": True, "demo": True}
    return {"authenticated": auth.valid_session(request.cookies.get(auth.COOKIE_NAME))}


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------


def _internal_headers() -> dict:
    return {INTERNAL_TOKEN_HEADER: config.INTERNAL_TOKEN, USER_ID_HEADER: config.USER_ID}


async def _health(http: httpx.AsyncClient, name: str, url: str) -> dict:
    try:
        r = await http.get(f"{url}/health", headers=_internal_headers(), timeout=5)
        r.raise_for_status()
        return {"name": name, "ok": True, **r.json()}
    except Exception as exc:  # caído, token incorrecto, timeout…
        return {"name": name, "ok": False, "error": str(exc) or type(exc).__name__}


@app.get("/api/system", dependencies=[Depends(require_session)])
async def system_status(request: Request) -> dict:
    http: httpx.AsyncClient = request.app.state.http
    services = await asyncio.gather(*(_health(http, n, u) for n, u in config.SERVICES.items()))
    web = {"name": "web", "ok": True, "service": "web", "version": VERSION, "rss_mb": _rss_mb()}
    return {"pi": await run_in_threadpool(system.snapshot), "services": [web, *services],
            "reboots": await run_in_threadpool(boots.history)}


@app.get("/api/network", dependencies=[Depends(require_session)])
async def network_history(request: Request, hours: int = 24) -> dict:
    if hours not in network.RANGES:
        raise ServiceError("bad_range", f"hours debe ser uno de {sorted(network.RANGES)}", 422)
    return await run_in_threadpool(network.history, request.app.state.network, hours)


@app.get("/api/watchdog", dependencies=[Depends(require_session)])
async def get_watchdog(request: Request) -> dict:
    """Ajustes > Sistema: umbrales de la vigilancia y lo que está mal ahora mismo."""
    return {"settings": await run_in_threadpool(watchdog.get), "limits": {f"{a}.{b}": v for (a, b), v in watchdog.LIMITS.items()},
            "enabled": config.WATCHDOG, **request.app.state.watchdog.status()}


@app.post("/api/watchdog", dependencies=[Depends(require_session)])
async def save_watchdog(request: Request) -> dict:
    try:
        body = await request.json()
    except ValueError:
        raise ServiceError("bad_json", "El cuerpo no es JSON", 422)
    await run_in_threadpool(watchdog.update, body)
    return await get_watchdog(request)


@app.post("/api/watchdog/test", dependencies=[Depends(require_session)])
async def test_watchdog(request: Request) -> dict:
    try:
        await request.app.state.watchdog.send("🛡️ Prueba de la vigilancia de la Pi: los avisos llegan bien.")
    except Exception as exc:
        raise ServiceError("telegram_error", f"No se pudo enviar: {exc}", 502)
    return {"sent": True}


@app.get("/api/appearance", dependencies=[Depends(require_session)])
async def get_appearance() -> dict:
    return await run_in_threadpool(appearance.load)


@app.post("/api/appearance", dependencies=[Depends(require_session)])
async def save_appearance(request: Request) -> dict:
    try:
        body = await request.json()
    except ValueError:
        raise ServiceError("bad_json", "El cuerpo no es JSON", 422)
    return await run_in_threadpool(appearance.save, body)


@app.api_route("/api/{service}/{path:path}", methods=["GET", "POST"], dependencies=[Depends(require_session)])
async def proxy(service: str, path: str, request: Request) -> Response:
    base = config.SERVICES.get(service)
    if base is None:
        raise ServiceError("unknown_service", f"Servicio desconocido: {service}", 404)
    if request.method == "POST" and (service, path) not in config.ALLOWED_POSTS:
        raise ServiceError("read_only", "La web es de solo lectura", 405)
    http: httpx.AsyncClient = request.app.state.http
    try:
        upstream = await http.request(
            request.method, f"{base}/api/{path}", params=request.query_params.multi_items(),  # multi: ?tag=a&tag=b son dos
            content=await request.body() if request.method == "POST" else None,
            headers={**_internal_headers(), "Content-Type": "application/json"},
        )
    except httpx.HTTPError as exc:
        raise ServiceError("service_unavailable", f"{service} no responde: {exc}", 502)
    return Response(upstream.content, status_code=upstream.status_code,
                    media_type=upstream.headers.get("content-type", "application/json"))


@app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def api_not_found(rest: str) -> None:
    raise ServiceError("not_found", "Ruta de API desconocida", 404)


# ---------------------------------------------------------------------------
# SPA
# ---------------------------------------------------------------------------

_NO_BUILD = """<!doctype html><meta charset="utf-8"><title>virtual-brain-hub</title>
<p style="font-family:sans-serif">La web no está compilada todavía. Ejecuta <code>scripts/deploy-web.sh</code>.</p>"""


@app.get("/{path:path}", include_in_schema=False)
async def spa(path: str) -> Response:
    root = config.SPA_DIR.resolve()
    if path:
        candidate = (root / path).resolve()
        # Ficheros de la build (assets con hash, favicon…); nunca fuera de la carpeta.
        if candidate.is_file() and candidate.is_relative_to(root):
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return FileResponse(candidate, headers={"Cache-Control": cache})
    index = root / "index.html"
    if not index.is_file():
        return HTMLResponse(_NO_BUILD, status_code=503)
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
