"""Cliente de los servicios de dominio: descubre tools y contexto y ejecuta llamadas.

Las tools se exponen al LLM con prefijo de servicio: "tasks__create_task".
Un servicio caído no tumba al bot: se omite y se registra.
"""

import asyncio
import json
import logging
from dataclasses import dataclass, field
from typing import Any

import httpx

from svc_common import INTERNAL_TOKEN_HEADER, USER_ID_HEADER

logger = logging.getLogger(__name__)

SEP = "__"


@dataclass
class UserToolkit:
    """Lo que un usuario puede usar en este mensaje."""

    tools: list[dict] = field(default_factory=list)          # formato OpenAI
    contexts: dict[str, str] = field(default_factory=dict)   # servicio -> texto
    unavailable: list[str] = field(default_factory=list)     # servicios que no respondieron


class ServiceHub:
    def __init__(self, services: dict[str, str], internal_token: str, timeout: float = 30,
                 transport: httpx.AsyncBaseTransport | None = None):
        self.services = services
        self._client = httpx.AsyncClient(
            headers={INTERNAL_TOKEN_HEADER: internal_token},
            timeout=timeout,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _service_toolkit(self, name: str, url: str, user_id: str) -> tuple[list[dict], str]:
        headers = {USER_ID_HEADER: user_id}
        tools_resp, ctx_resp = await asyncio.gather(
            self._client.get(f"{url}/tools", headers=headers),
            self._client.get(f"{url}/prompt-context", headers=headers),
        )
        tools_resp.raise_for_status()
        ctx_resp.raise_for_status()
        tools = [
            {
                "type": "function",
                "function": {
                    "name": f"{name}{SEP}{t['name']}",
                    "description": t["description"],
                    "parameters": t["parameters"],
                },
            }
            for t in tools_resp.json()["tools"]
        ]
        return tools, ctx_resp.json().get("text", "")

    async def toolkit_for(self, user_id: str) -> UserToolkit:
        kit = UserToolkit()
        names = list(self.services)
        results = await asyncio.gather(
            *(self._service_toolkit(n, self.services[n], user_id) for n in names),
            return_exceptions=True,
        )
        for name, result in zip(names, results):
            if isinstance(result, BaseException):
                logger.error("[Servicios] %s no disponible: %s", name, result)
                kit.unavailable.append(name)
                continue
            tools, context = result
            kit.tools.extend(tools)
            if context:
                kit.contexts[name] = context
        return kit

    async def call_tool(self, qualified_name: str, args: dict[str, Any], user_id: str) -> str:
        """Ejecuta una tool y devuelve el texto que se pasa al LLM (resultado o error)."""
        service, sep, tool = qualified_name.partition(SEP)
        url = self.services.get(service)
        if not sep or url is None:
            return json.dumps({"error": f"Herramienta desconocida: {qualified_name}"}, ensure_ascii=False)
        try:
            resp = await self._client.post(f"{url}/tools/{tool}", json=args, headers={USER_ID_HEADER: user_id})
        except httpx.HTTPError as exc:
            logger.error("[Servicios] fallo llamando a %s: %s", qualified_name, exc)
            return json.dumps({"error": f"El servicio {service} no responde"}, ensure_ascii=False)
        try:
            body = resp.json()
        except ValueError:
            body = {"error": {"message": resp.text[:500]}}
        if resp.is_success:
            return json.dumps(body.get("result"), ensure_ascii=False)
        message = body.get("error", {}).get("message", f"HTTP {resp.status_code}")
        return json.dumps({"error": message}, ensure_ascii=False)
