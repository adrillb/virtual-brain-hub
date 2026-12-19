"""Autenticación interna entre servicios (token compartido en cabecera)."""

import hmac
import os

from fastapi import Header

from .errors import ServiceError

INTERNAL_TOKEN_HEADER = "X-Internal-Token"
USER_ID_HEADER = "X-User-Id"


def _expected_token() -> str:
    token = os.environ.get("INTERNAL_TOKEN", "")
    if not token:
        # Fallar cerrado: sin token configurado no se acepta ninguna petición.
        raise ServiceError("misconfigured", "INTERNAL_TOKEN no está configurado", 500)
    return token


async def require_internal_token(
    x_internal_token: str | None = Header(default=None, alias=INTERNAL_TOKEN_HEADER),
) -> None:
    expected = _expected_token()
    if not x_internal_token or not hmac.compare_digest(x_internal_token, expected):
        raise ServiceError("unauthorized", "Token interno inválido o ausente", 401)


async def require_user_id(
    x_user_id: str | None = Header(default=None, alias=USER_ID_HEADER),
) -> str:
    if not x_user_id or not x_user_id.strip():
        raise ServiceError("missing_user", f"Falta la cabecera {USER_ID_HEADER}", 400)
    return x_user_id.strip()
