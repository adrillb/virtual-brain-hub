"""Demostración: enseñar la web con datos inventados (services/demo), sin que se pueda llegar a los de verdad.

Quien ha entrado con la contraseña puede cambiar su sesión por una de demostración, con su propia cookie. Con ella,
todo /api va al proceso de la demostración y nunca a los servicios: se decide aquí, antes de mirar ninguna ruta. Esa
cookie no abre nada más, así que para volver a los datos reales hay que poner otra vez la contraseña.
"""

import asyncio
import time

import httpx
from fastapi import Request
from fastapi.responses import Response

from svc_common import ServiceError
from svc_common.errors import error_response

from . import auth, config

POLL_S = .3


def active(request: Request) -> bool:
    return auth.valid_demo(request.cookies.get(auth.DEMO_COOKIE_NAME))


async def start(http: httpx.AsyncClient) -> None:
    """Enciende la demostración con los datos del principio y espera a que esté lista.

    La primera petición la enciende (vbh-demo.socket). Si ya se había usado, se reinicia y cambia su `boot`.
    """
    deadline = time.monotonic() + config.DEMO_START_S
    try:
        r = await http.post(f"{config.DEMO_URL}/demo/reset", timeout=config.DEMO_START_S)
        r.raise_for_status()
        before = r.json()
        while not before["ready"]:
            await asyncio.sleep(POLL_S)
            if time.monotonic() > deadline:
                raise ServiceError("demo_slow", "La demostración está tardando demasiado. Prueba otra vez en un minuto.", 504)
            try:
                r = await http.get(f"{config.DEMO_URL}/demo/status", timeout=config.DEMO_START_S)
            except httpx.TransportError:
                continue                    # justo se estaba cerrando la anterior
            if r.is_success and r.json()["boot"] != before["boot"]:
                return
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise ServiceError("demo_unavailable", "La demostración no se ha podido abrir en la Pi", 502) from exc


async def forward(http: httpx.AsyncClient, request: Request) -> Response:
    """Reenvía una petición de /api tal cual. Sin el token interno, el usuario ni las cookies: allí no hacen falta."""
    try:
        upstream = await http.request(
            request.method, f"{config.DEMO_URL}{request.url.path}", params=request.query_params.multi_items(),
            content=await request.body(), headers={"Content-Type": "application/json"}, timeout=config.DEMO_START_S)
    except httpx.HTTPError:
        return error_response(502, "demo_unavailable", "La demostración no responde")
    return Response(upstream.content, status_code=upstream.status_code,
                    media_type=upstream.headers.get("content-type", "application/json"))
