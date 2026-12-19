"""Registro de tools para el LLM y router /tools.

Cada servicio declara sus tools con `ToolRegistry.tool(...)`. El bot las descubre con
`GET /tools` y las ejecuta con `POST /tools/{name}`; el servicio decide los permisos.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, Header
from starlette.concurrency import run_in_threadpool

from .auth import USER_ID_HEADER, require_user_id
from .errors import ServiceError

Access = Literal["read", "write"]

# authorize(user_id, tool, args) -> None; lanza ServiceError("forbidden", ..., 403) si no procede.
Authorizer = Callable[[str, "Tool", dict[str, Any]], None]
# visible(user_id, tool) -> bool; decide qué tools ve cada usuario en GET /tools.
Visibility = Callable[[str, "Tool"], bool]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    access: Access
    func: Callable[..., Any]

    def schema(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
            "access": self.access,
        }


def allow_all(_user_id: str, _tool: Tool, _args: dict[str, Any]) -> None:
    return None


def show_all(_user_id: str, _tool: Tool) -> bool:
    return True


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def tool(
        self,
        name: str,
        description: str,
        parameters: dict[str, Any] | None = None,
        access: Access = "read",
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Decorador. La función recibe `user_id` y los argumentos como kwargs."""

        def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
            if name in self._tools:
                raise ValueError(f"Tool duplicada: {name}")
            self._tools[name] = Tool(
                name=name,
                description=description,
                parameters=parameters or {"type": "object", "properties": {}},
                access=access,
                func=func,
            )
            return func

        return decorator

    def get(self, name: str) -> Tool:
        tool = self._tools.get(name)
        if tool is None:
            raise ServiceError("unknown_tool", f"La tool '{name}' no existe", 404)
        return tool

    def all(self) -> list[Tool]:
        return list(self._tools.values())


def _check_args(tool: Tool, args: dict[str, Any]) -> None:
    """Validación mínima: requeridos presentes y sin argumentos desconocidos."""
    props = tool.parameters.get("properties", {})
    missing = [p for p in tool.parameters.get("required", []) if p not in args]
    unknown = [a for a in args if a not in props]
    if missing or unknown:
        parts = []
        if missing:
            parts.append(f"faltan: {', '.join(missing)}")
        if unknown:
            parts.append(f"desconocidos: {', '.join(unknown)}")
        raise ServiceError("invalid_arguments", f"Argumentos inválidos ({'; '.join(parts)})", 422)


def build_tools_router(
    registry: ToolRegistry,
    authorize: Authorizer,
    visible: Visibility = show_all,
) -> APIRouter:
    router = APIRouter()

    @router.get("/tools")
    async def list_tools(
        x_user_id: str | None = Header(default=None, alias=USER_ID_HEADER),
    ) -> dict[str, Any]:
        """Sin X-User-Id devuelve todas; con él, solo las que ese usuario puede usar."""
        tools = registry.all()
        if x_user_id:
            tools = [t for t in tools if visible(x_user_id.strip(), t)]
        return {"tools": [t.schema() for t in tools]}

    @router.post("/tools/{name}")
    async def call_tool(
        name: str,
        args: dict[str, Any] = Body(default_factory=dict),
        user_id: str = Depends(require_user_id),
    ) -> dict[str, Any]:
        tool = registry.get(name)
        _check_args(tool, args)
        authorize(user_id, tool, args)
        # Las tools pueden ser bloqueantes (requests, pandas): se ejecutan fuera del event loop.
        result = await run_in_threadpool(tool.func, user_id=user_id, **args)
        return {"result": result}

    return router
