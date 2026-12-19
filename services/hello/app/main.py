"""Servicio plantilla: copia esta carpeta para crear un servicio de dominio nuevo."""

from fastapi import APIRouter

from svc_common import ToolRegistry, create_service

SERVICE_NAME = "hello"
VERSION = "0.1.0"

registry = ToolRegistry()


@registry.tool(
    name="echo",
    description="Devuelve el texto recibido. Sirve para comprobar que el bot llega al servicio.",
    parameters={
        "type": "object",
        "properties": {"text": {"type": "string", "description": "Texto a devolver"}},
        "required": ["text"],
    },
)
def echo(user_id: str, text: str) -> dict:
    return {"text": text, "user_id": user_id}


# Endpoints propios para los dashboards: se montan bajo /api.
api = APIRouter()


@api.get("/greeting")
async def greeting() -> dict:
    return {"message": "Hola desde virtual-brain-hub"}


app = create_service(SERVICE_NAME, VERSION, registry=registry, routers=[api])
