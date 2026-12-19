"""Fábrica de servicios: monta auth interna, errores, /health y /tools."""

import time
from collections.abc import Sequence

from fastapi import APIRouter, Depends, FastAPI

from .auth import require_internal_token
from .errors import install_error_handlers
from .tools import Authorizer, ToolRegistry, allow_all, build_tools_router


def _rss_mb() -> float | None:
    """Memoria residente actual del proceso (Linux)."""
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        pass
    return None


def create_service(
    name: str,
    version: str,
    registry: ToolRegistry | None = None,
    authorize: Authorizer = allow_all,
    routers: Sequence[APIRouter] = (),
) -> FastAPI:
    """Crea la app FastAPI de un servicio. Todas las rutas exigen el token interno."""
    started = time.monotonic()
    app = FastAPI(
        title=name,
        version=version,
        dependencies=[Depends(require_internal_token)],
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    install_error_handlers(app)

    @app.get("/health")
    async def health() -> dict:
        return {
            "service": name,
            "version": version,
            "status": "ok",
            "uptime_s": round(time.monotonic() - started),
            "rss_mb": _rss_mb(),
        }

    app.include_router(build_tools_router(registry or ToolRegistry(), authorize))
    for router in routers:
        app.include_router(router, prefix="/api")
    return app
