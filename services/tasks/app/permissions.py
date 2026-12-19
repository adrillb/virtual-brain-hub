"""Usuarios y permisos de tasks-svc (portado de virtual-brain/users.py y bot.py).

users.json (no versionado) tiene la misma forma que en virtual-brain:
  {"users": {"<telegram_id>": {"name", "role", "projects": {"<project_id>": "ro"|"rw"},
             "allowed_sections": {"<project_id>": [section_id, ...]},
             "project_member_id", "daily_summary": {...}}}}
Se recarga solo cuando cambia su fecha de modificación.
"""

import json
import logging
import threading
from dataclasses import dataclass, field
from typing import Any

from svc_common import ServiceError, Tool

from . import config
from . import meistertask as mt

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class UserConfig:
    telegram_id: str
    name: str
    role: str
    projects: dict[int, str]                                  # {project_id: "ro"|"rw"}
    allowed_sections: dict[int, frozenset[int]] = field(default_factory=dict)
    project_member_id: int | None = None
    daily_summary: dict[str, Any] = field(default_factory=dict)

    def can(self, project_id: int | None, section_id: int | None = None, *, write: bool = False) -> bool:
        """Sin section_id comprueba solo el proyecto; con él, también la restricción de secciones."""
        perm = self.projects.get(project_id) if project_id is not None else None
        if perm is None or (write and perm != "rw"):
            return False
        if section_id is None:
            return True
        restricted = self.allowed_sections.get(project_id)
        return restricted is None or section_id in restricted

    @property
    def has_write(self) -> bool:
        return any(p == "rw" for p in self.projects.values())


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _parse_user(telegram_id: str, raw: dict) -> UserConfig:
    projects = {}
    for pid, perm in (raw.get("projects") or {}).items():
        perm = str(perm).lower().strip()
        if _int(pid) is not None and perm in {"ro", "rw"}:
            projects[_int(pid)] = perm
    allowed = {}
    for pid, sections in (raw.get("allowed_sections") or {}).items():
        if _int(pid) is not None and isinstance(sections, list):
            allowed[_int(pid)] = frozenset(s for s in map(_int, sections) if s is not None)
    member_id = _int(raw.get("project_member_id"))
    daily = raw.get("daily_summary") or {}
    return UserConfig(
        telegram_id=str(telegram_id),
        name=str(raw.get("name", "")).strip(),
        role=str(raw.get("role", "user")).strip().lower() or "user",
        projects=projects,
        allowed_sections=allowed,
        project_member_id=member_id if member_id and member_id > 0 else None,
        daily_summary={
            "enabled": bool(daily.get("enabled", False)),
            "project_ids": [p for p in map(_int, daily.get("project_ids", [])) if p is not None],
            "include_health": bool(daily.get("include_health", False)),
        },
    )


class UserStore:
    def __init__(self, path=None):
        self.path = path or config.USERS_FILE
        self._mtime: float | None = None
        self._users: dict[str, UserConfig] = {}
        self._lock = threading.Lock()

    def all(self) -> dict[str, UserConfig]:
        with self._lock:
            try:
                mtime = self.path.stat().st_mtime
            except FileNotFoundError:
                logger.warning("No existe el fichero de usuarios %s", self.path)
                self._users, self._mtime = {}, None
                return self._users
            if mtime != self._mtime:
                try:
                    raw = json.loads(self.path.read_text(encoding="utf-8")).get("users", {})
                    self._users = {str(k): _parse_user(k, v) for k, v in raw.items() if isinstance(v, dict)}
                except (OSError, ValueError, AttributeError) as exc:
                    logger.error("No se pudo leer %s: %s", self.path, exc)
                    self._users = {}
                self._mtime = mtime
            return self._users

    def get(self, telegram_id: str) -> UserConfig | None:
        return self.all().get(str(telegram_id))


users = UserStore()


# ---------------------------------------------------------------------------
# Cachés de entidades: a qué proyecto/sección pertenece cada tarea, sección o item.
# ---------------------------------------------------------------------------

_cache_lock = threading.Lock()
_section_project: dict[int, int] = {}
_task_location: dict[int, tuple[int, int]] = {}        # task_id -> (project_id, section_id)
_checklist_item_task: dict[int, int] = {}


def _section_project_id(section_id: int) -> int:
    with _cache_lock:
        if section_id in _section_project:
            return _section_project[section_id]
    data = mt.get_section(section_id)
    project_id = _int(data.get("project_id"))
    if project_id is None:
        raise ServiceError("not_found", f"No se pudo resolver el proyecto de la sección {section_id}", 404)
    with _cache_lock:
        _section_project[section_id] = project_id
    return project_id


def _task_location_of(task_id: int) -> tuple[int, int]:
    with _cache_lock:
        if task_id in _task_location:
            return _task_location[task_id]
    data = mt.get_task(task_id)
    project_id, section_id = _int(data.get("project_id")), _int(data.get("section_id"))
    if project_id is None or section_id is None:
        raise ServiceError("not_found", f"No se pudo resolver el proyecto/sección de la tarea {task_id}", 404)
    remember_task(task_id, project_id, section_id)
    return project_id, section_id


def remember_task(task_id: int, project_id: int, section_id: int) -> None:
    with _cache_lock:
        _task_location[task_id] = (project_id, section_id)
        _section_project[section_id] = project_id


def remember_checklist_items(task_id: int, item_ids) -> None:
    with _cache_lock:
        for item_id in item_ids:
            _checklist_item_task[item_id] = task_id


def clear_caches() -> None:
    with _cache_lock:
        _section_project.clear()
        _task_location.clear()
        _checklist_item_task.clear()


# ---------------------------------------------------------------------------
# Comprobación previa (gancho `authorize` de svc_common)
# ---------------------------------------------------------------------------

# Tools cuyo objetivo es una sección (section_id) o una tarea (task_id).
SECTION_TOOLS = {"get_section_tasks", "create_task", "create_task_with_checklist"}
TASK_TOOLS = {
    "get_task", "get_task_comments", "create_comment", "get_task_checklist_items",
    "create_checklist_item", "complete_task", "reopen_task", "assign_task",
    "set_task_due_date", "trash_task",
}
CHECKLIST_ITEM_TOOLS = {"update_checklist_item", "delete_checklist_item"}


def _forbidden(write: bool, project_id: int, section_id: int | None = None) -> ServiceError:
    action = "escritura" if write else "lectura"
    target = f"la sección {section_id} del proyecto {project_id}" if section_id else f"el proyecto {project_id}"
    return ServiceError("forbidden", f"No tienes permiso de {action} para {target}", 403)


def _require(user: UserConfig, project_id: int, section_id: int | None, write: bool) -> None:
    if not user.can(project_id, write=write):
        raise _forbidden(write, project_id)
    if section_id is not None and not user.can(project_id, section_id, write=write):
        raise _forbidden(write, project_id, section_id)


def _arg_int(args: dict, name: str) -> int:
    value = _int(args.get(name))
    if value is None:
        raise ServiceError("invalid_arguments", f"{name} inválido", 422)
    return value


def authorize(user_id: str, tool: Tool, args: dict[str, Any]) -> None:
    user = users.get(user_id)
    if user is None:
        raise ServiceError("unknown_user", "Usuario no autorizado", 403)
    write = tool.access == "write"
    name = tool.name

    if name == "move_task" or (name == "update_task" and _int(args.get("section_id"))):
        # Origen y destino deben ser escribibles.
        src_project, src_section = _task_location_of(_arg_int(args, "task_id"))
        _require(user, src_project, src_section, True)
        dst_section = _arg_int(args, "section_id")
        _require(user, _section_project_id(dst_section), dst_section, True)
        return

    if args.get("project_id") not in (None, ""):
        _require(user, _arg_int(args, "project_id"), None, write)
        return

    if name in SECTION_TOOLS:
        section_id = _arg_int(args, "section_id")
        _require(user, _section_project_id(section_id), section_id, write)
        return

    if name in TASK_TOOLS or name == "update_task":
        project_id, section_id = _task_location_of(_arg_int(args, "task_id"))
        _require(user, project_id, section_id, write)
        return

    if name in CHECKLIST_ITEM_TOOLS:
        item_id = _arg_int(args, "checklist_item_id")
        with _cache_lock:
            task_id = _checklist_item_task.get(item_id)
        if task_id is None:
            raise ServiceError(
                "unknown_checklist_item",
                "No se pueden validar permisos de ese checklist_item_id todavía. "
                "Primero consulta los items del checklist de la tarea.",
                409,
            )
        project_id, section_id = _task_location_of(task_id)
        _require(user, project_id, section_id, True)
        return

    if write:
        # Cualquier tool de escritura nueva debe tener una regla explícita arriba.
        raise ServiceError("forbidden", f"La tool {name} no tiene regla de permisos", 403)
    # Resto de lecturas globales (get_projects, get_all_tasks…): se filtran después.


def visible(user_id: str, tool: Tool) -> bool:
    user = users.get(user_id)
    if user is None:
        return False
    return tool.access == "read" or user.has_write


# ---------------------------------------------------------------------------
# Filtrado posterior: quitar de los resultados lo que el usuario no puede leer.
# ---------------------------------------------------------------------------


def _readable(user: UserConfig, project_id: Any, section_id: Any) -> bool:
    project_id, section_id = _int(project_id), _int(section_id)
    if project_id is None or not user.can(project_id):
        return False
    restricted = user.allowed_sections.get(project_id)
    return restricted is None or (section_id is not None and section_id in restricted)


def filter_result(user_id: str, tool_name: str, args: dict[str, Any], result: Any) -> Any:
    user = users.get(user_id)
    if user is None:
        return [] if isinstance(result, list) else None

    if tool_name == "get_projects":
        return [p for p in result if user.can(_int(p.get("id")))]
    if tool_name in {"get_sections", "get_project_sections"}:
        fallback_project = args.get("project_id")
        return [s for s in result if _readable(user, s.get("project_id") or fallback_project, s.get("id"))]
    if tool_name in {"get_all_tasks", "get_my_tasks", "search_tasks", "get_tasks_due"}:
        return [t for t in result if _readable(user, t.get("project_id"), t.get("section_id"))]
    if tool_name == "get_task" and not _readable(user, result.get("project_id"), result.get("section_id")):
        raise ServiceError("forbidden", "No tienes permiso para leer esa tarea", 403)
    return result


def remember_entities(tool_name: str, args: dict[str, Any], result: Any) -> None:
    """Aprende ubicaciones a partir de resultados (necesario para validar checklist items)."""
    if tool_name in {"create_task", "create_task_with_checklist"} and isinstance(result, dict):
        task_id, section_id = _int(result.get("id")), _int(args.get("section_id"))
        if task_id is not None and section_id is not None:
            remember_task(task_id, _section_project_id(section_id), section_id)
    elif tool_name == "get_task_checklist_items" and isinstance(result, list):
        task_id = _int(args.get("task_id"))
        if task_id is not None:
            remember_checklist_items(task_id, [i for i in (_int(x.get("id")) for x in result) if i is not None])
    elif tool_name == "create_checklist_item" and isinstance(result, dict):
        task_id, item_id = _int(args.get("task_id")), _int(result.get("id"))
        if task_id is not None and item_id is not None:
            remember_checklist_items(task_id, [item_id])
    elif tool_name in {"move_task", "update_task"} and isinstance(result, dict):
        # La tarea ha podido cambiar de sección: olvidar su ubicación cacheada.
        task_id = _int(args.get("task_id"))
        with _cache_lock:
            _task_location.pop(task_id, None)
