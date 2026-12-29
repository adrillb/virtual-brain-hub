"""MeisterTask de mentira: las rutas de su API que usa tasks-svc, con proyectos y tareas inventados."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException

from .runtime import TIMEZONE, USER_ID

CASA, TRABAJO, HEALTH, FECHAS = 100, 200, 300, 400
PROJECTS = {CASA: "Casa", TRABAJO: "Trabajo", HEALTH: "Health", FECHAS: "Fechas"}
SECTIONS = {
    101: (CASA, "Pendiente"), 102: (CASA, "En marcha"), 103: (CASA, "Compra"),
    201: (TRABAJO, "Por hacer"), 202: (TRABAJO, "En curso"), 203: (TRABAJO, "En revisión"),
    **{301 + i: (HEALTH, d) for i, d in enumerate(
        ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"))},
    401: (FECHAS, "Cumpleaños"),
}
USERS = {"users": {USER_ID: {
    "name": "Álex", "role": "admin", "project_member_id": 1, "projects": {str(p): "rw" for p in PROJECTS},
    "daily_summary": {"enabled": True, "project_ids": [CASA, TRABAJO], "include_health": True}}}}

# (sección, nombre, días desde hoy o None, hora o None, notas)
_OPEN = [
    (101, "Llamar al fontanero por el grifo", -3, None, "El de la cocina gotea."),
    (201, "Enviar el informe trimestral", -1, "12:00", ""),
    (103, "Comprar bombillas para el pasillo", 0, None, "Rosca fina, luz cálida."),
    (102, "Regar las plantas de la terraza", 0, "20:30", ""),
    (202, "Reunión de seguimiento", 0, "10:00", "Llevar la lista de dudas."),
    (203, "Revisar la presentación de Carla", 0, None, ""),
    (201, "Preparar la formación", 1, "09:30", ""),
    (101, "Sacar la ropa de temporada", 2, None, ""),
    (202, "Actualizar la hoja de proveedores", 3, None, "Faltan tres por contestar."),
    (101, "Revisión de la caldera", 4, "17:00", "Traen ellos el recambio."),
    (203, "Cerrar el presupuesto del año", 6, "13:00", ""),
    (201, "Pedir vacaciones", 12, None, ""),
    (101, "Pintar la habitación pequeña", 25, None, "Gris claro."),
    (101, "Ordenar el trastero", None, None, ""),
    (103, "Mirar estanterías nuevas", None, None, "80 cm de ancho como mucho."),
    (102, "Montar la mesa plegable", None, None, ""),
    (201, "Ideas para la web interna", None, None, "Buscador, directorio y calendario."),
    (202, "Documentar el proceso de altas", None, None, ""),
]
_DONE = [
    (101, "Cambiar la cerradura del buzón", 2), (201, "Enviar facturas pendientes", 3), (103, "Comprar filtros de café", 5),
    (202, "Entrevista a candidatos", 8), (101, "Limpiar los canalones", 13), (203, "Revisar contratos", 17),
    (102, "Arreglar la persiana", 24), (201, "Plan de formación", 33), (101, "Colgar los cuadros", 47),
    (202, "Migrar la carpeta compartida", 60), (103, "Comprar una regleta", 75), (201, "Cierre del trimestre", 92),
]
_HEALTH = [["30 min de paseo", "Estiramientos de espalda"], ["Fuerza: piernas", "Cena ligera"], ["Yoga suave", "2 litros de agua"],
           ["Fuerza: brazos", "Fruta a media tarde"], ["Correr 5 km", "Dormir 8 horas"], ["Ruta por el monte"],
           ["Descanso", "Preparar la comida de la semana"]]
# Para «Traer de MeisterTask», en Cumpleaños: (nombre, días desde hoy; None = sin fecha)
_BIRTHDAYS = [("🎂 Tía Rosario", 33), ("🎂 Bruno", 71), ("⛪ Carmen", 118), ("🎂 Prima Noa", 204), ("🎂 Vecino del 3.º", None)]


def _due(today: date, days: int | None, hour: str | None) -> str:
    if days is None:
        return ""
    day = today + timedelta(days=days)
    if not hour:
        return day.isoformat()
    local = datetime.combine(day, time.fromisoformat(hour), ZoneInfo(TIMEZONE))
    return local.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def tasks() -> list[dict]:
    today = datetime.now(ZoneInfo(TIMEZONE)).date()
    out: list[dict] = []

    def add(section: int, name: str, due: str = "", notes: str = "", done: int | None = None) -> None:
        project, section_name = SECTIONS[section]
        out.append({"id": 1000 + len(out), "name": name, "notes": notes, "status": 1 if done is None else 2,
                    "section_id": section, "section_name": section_name, "project_id": project, "due": due,
                    "assigned_to_id": 1, "token": None,         # sin token: no se enlaza a una tarea que no existe
                    "status_updated_at": None if done is None else _due(today, -done, "18:00")})

    for section, name, days, hour, notes in _OPEN:
        add(section, name, _due(today, days, hour), notes)
    for i, names in enumerate(_HEALTH):
        for name in names:
            add(301 + i, name)
    for name, days in _BIRTHDAYS:
        add(401, name, _due(today, days, None))
    for section, name, ago in _DONE:
        add(section, name, _due(today, -ago - 1, None), done=ago)
    return out


def build_router() -> APIRouter:
    router = APIRouter()
    items = tasks()

    @router.get("/projects")
    async def projects() -> list[dict]:
        return [{"id": k, "name": v, "status": 1} for k, v in PROJECTS.items()]

    @router.get("/projects/{project_id}/sections")
    async def sections(project_id: int) -> list[dict]:
        return [{"id": k, "name": name, "project_id": p} for k, (p, name) in SECTIONS.items() if p == project_id]

    @router.get("/sections/{section_id}/tasks")
    async def section_tasks(section_id: int) -> list[dict]:
        return [t for t in items if t["section_id"] == section_id and t["status"] == 1]

    @router.get("/sections/{section_id}")
    async def section(section_id: int) -> dict:
        return {"id": section_id, "name": SECTIONS[section_id][1], "project_id": SECTIONS[section_id][0]}

    @router.post("/sections/{section_id}/tasks")
    async def create(section_id: int, body: dict) -> dict:
        project, name = SECTIONS[section_id]
        items.append({"id": 1000 + len(items), "name": body["name"], "notes": body.get("notes", ""), "status": 1,
                      "section_id": section_id, "section_name": name, "project_id": project, "due": body.get("due") or "",
                      "assigned_to_id": 1, "token": None, "status_updated_at": None})
        return items[-1]

    def find(task_id: int) -> dict:
        task = next((t for t in items if t["id"] == task_id), None)
        if task is None:
            raise HTTPException(404)
        return task

    @router.get("/tasks/{task_id}")
    async def one(task_id: int) -> dict:
        return find(task_id)

    @router.put("/tasks/{task_id}")
    async def change(task_id: int, body: dict) -> dict:
        task = find(task_id)
        if body.get("status", task["status"]) != task["status"]:
            task["status_updated_at"] = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        task.update(body)
        return task

    @router.get("/tasks")
    async def all_tasks(status: str = "open", page: int = 1) -> list[dict]:
        wanted = 2 if status == "completed" else 1
        return [t for t in items if t["status"] == wanted] if page == 1 else []

    return router
