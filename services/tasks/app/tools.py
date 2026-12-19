"""Registro de las tools de MeisterTask y contexto para el prompt del bot."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from svc_common import ToolRegistry

from . import config
from . import meistertask as mt
from . import permissions as perms

_SCHEMAS: dict[str, dict] = json.loads(
    (Path(__file__).parent / "tool_schemas.json").read_text(encoding="utf-8")
)

WRITE_TOOLS = {
    "create_task", "create_task_with_checklist", "update_task", "complete_task", "reopen_task",
    "move_task", "assign_task", "set_task_due_date", "trash_task", "create_checklist_item",
    "update_checklist_item", "delete_checklist_item", "create_comment",
}

registry = ToolRegistry()


def _guarded(name: str, func: Callable[..., Any]) -> Callable[..., Any]:
    """Ejecuta la función de MeisterTask, aprende entidades y filtra el resultado.

    La comprobación previa de permisos la hace `permissions.authorize` (gancho de svc_common).
    """

    def run(user_id: str, **args: Any) -> Any:
        result = func(**args)
        perms.remember_entities(name, args, result)
        return perms.filter_result(user_id, name, args, result)

    return run


for _name, _schema in _SCHEMAS.items():
    registry.tool(
        name=_name,
        description=_schema["description"],
        parameters=_schema["parameters"],
        access="write" if _name in WRITE_TOOLS else "read",
    )(_guarded(_name, getattr(mt, _name)))


# ---------------------------------------------------------------------------
# Contexto para el prompt de sistema del bot
# ---------------------------------------------------------------------------

PROMPT_BASE = (
    "Gestionas proyectos en MeisterTask. Usa las herramientas paso a paso: "
    "primero busca el proyecto, luego la sección, y después ejecuta la acción. "
    "Para el campo 'due' de las tareas, convierte siempre la hora local del usuario a UTC "
    "(formato YYYY-MM-DDTHH:MM:SSZ), o usa YYYY-MM-DD si solo hay fecha."
)
# Reglas personales (lista de la compra, asignaciones…): fichero no versionado.
PROMPT_RULES_FILE = config.SERVICE_DIR / "prompt_rules.txt"


def prompt_context(user_id: str) -> str:
    user = perms.users.get(user_id)
    if user is None:
        return ""
    lines = [PROMPT_BASE]
    if PROMPT_RULES_FILE.exists():
        lines.append(PROMPT_RULES_FILE.read_text(encoding="utf-8").strip())

    if not user.projects:
        lines.append("El usuario no tiene acceso a ningún proyecto de MeisterTask.")
    else:
        try:
            names = {p["id"]: p["name"] for p in mt.get_projects()}
        except Exception:
            names = {}
        lines.append("Permisos del usuario en proyectos de MeisterTask:")
        for pid in sorted(user.projects):
            level = "lectura y escritura" if user.projects[pid] == "rw" else "solo lectura"
            extra = ""
            if pid in user.allowed_sections:
                ids = ", ".join(map(str, sorted(user.allowed_sections[pid])))
                extra = f" (solo secciones: {ids})" if ids else " (sin secciones permitidas)"
            lines.append(f"- {names.get(pid, f'Proyecto {pid}')} (ID: {pid}) -> {level}{extra}")
        if not user.has_write:
            lines.append("IMPORTANTE: este usuario no tiene permisos de escritura en ningún proyecto.")
        lines.append("No accedas ni modifiques proyectos fuera de esta lista.")

    members = {u.name: u.project_member_id for u in perms.users.all().values() if u.name and u.project_member_id}
    if members:
        lines.append("IDs de miembro de MeisterTask para asignar tareas (assign_task o assigned_to_id), "
                     "úsalos directamente sin llamar a get_project_members:")
        lines.extend(f"- {n} -> person_id: {pid}" for n, pid in sorted(members.items()))
    return "\n".join(lines)
