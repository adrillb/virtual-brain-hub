"""Tools del bot para ToDos y Objetivos, y contexto para su prompt."""

from typing import Any

from svc_common import ServiceError, Tool, ToolRegistry

from . import config
from . import logic as lg
from . import people as pp
from . import settings as st
from . import reminders as rm

registry = ToolRegistry()

_DUE_PARAM = {"type": "string", "description": "Día (YYYY-MM-DD) cuando la etiqueta es date (fecha concreta)."}
_REMIND_PARAM = {"type": "string", "description": "Hora 'HH:MM' opcional: programa un aviso por Telegram a esa "
                                                  "hora, el día de remind_date o, si no se indica, el de la fecha límite."}
_REMIND_DATE_PARAM = {"type": "string", "description": "Día del aviso (YYYY-MM-DD), con remind_time. Obligatorio si es "
                                                       "long_term; en el resto, por defecto el último día del plazo."}
_URGENT_PARAM = {"type": "boolean", "description": "Urgente: el aviso se repite cada 10 minutos hasta que el usuario "
                                                   "lo confirme con el botón de Telegram. Solo si lo pide."}

_HORIZON_PARAM = {
    "type": "string",
    "enum": list(lg.HORIZONS),
    "description": "Etiqueta temporal: today (hoy), tomorrow (mañana), next_3_days (próximos 3 días), week (esta semana, hasta el "
                   "domingo), month (este mes), date (fecha concreta: indica due_date) o long_term (largo plazo, sin fecha).",
}


def _todo_out(t: dict) -> dict:
    return {"id": t["id"], "title": t["title"], "when": "Atrasado" if t["group"] == "overdue" else lg.HORIZONS[t["group"]],
            "fecha_concreta": t["horizon"] == "date", "due_date": t["due_date"],
            "overdue": t["overdue"], "tags": t["tags"], "note": t["note"] or None,
            "done": t["done_at"] is not None, "checklist": t.get("items") or None}


def _goal_out(g: dict) -> dict:
    return {"id": g["id"], "title": g["title"], "note": g["note"] or None, "target_date": g["target_date"],
            "progress": g["progress_value"], "done": g["done_at"] is not None,
            "milestones": g["milestones"]}


@registry.tool(
    name="list_todos",
    description="Lista los ToDos pendientes del usuario (cosas pequeñas que tiene que hacer), con su etiqueta "
                "temporal, fecha límite, si están atrasados y sus etiquetas. Filtra opcionalmente por etiqueta "
                "temporal o por etiqueta. Úsalo para '¿qué tengo pendiente hoy?' o antes de marcar o cambiar uno.",
    parameters={
        "type": "object",
        "properties": {
            "horizon": {**_HORIZON_PARAM, "enum": ["", *lg.HORIZONS, "overdue"],
                        "description": "Solo esta etiqueta temporal, u overdue para los atrasados. Vacío = todos."},
            "tag": {"type": "string", "description": "Solo los que tengan esta etiqueta (opcional)."},
        },
    },
)
def list_todos(user_id: str, horizon: str = "", tag: str = "") -> dict:
    todos = lg.list_todos()
    if horizon == "overdue":
        todos = [t for t in todos if t["overdue"]]
    elif horizon:
        key = lg.resolve_horizon(horizon)
        todos = [t for t in todos if t["group"] == key]
    if tag:
        todos = [t for t in todos if tag.lstrip("#").lower() in (g.lower() for g in t["tags"])]
    return {"today": lg.today().isoformat(), "todos": [_todo_out(t) for t in todos]}


@registry.tool(
    name="add_todo",
    description="Apunta un ToDo: algo que el usuario tiene que hacer y que no es una tarea de MeisterTask. "
                "Si no dice cuándo, pregunta o usa long_term si no corre prisa. Etiquetas libres (0 o más), "
                "reutiliza las que ya existen si encajan.",
    parameters={
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Qué hay que hacer, breve."},
            "horizon": _HORIZON_PARAM,
            "tags": {"type": "array", "items": {"type": "string"}, "description": "Etiquetas (opcional)."},
            "note": {"type": "string", "description": "Detalles (opcional)."},
            "checklist": {"type": "array", "items": {"type": "string"},
                          "description": "Lista de control opcional: pasos o cosas a marcar dentro del ToDo."},
            "due_date": _DUE_PARAM,
            "remind_time": _REMIND_PARAM,
            "remind_date": _REMIND_DATE_PARAM,
            "remind_urgent": _URGENT_PARAM,
        },
        "required": ["title", "horizon"],
    },
    access="write",
)
def add_todo(user_id: str, title: str, horizon: str, tags: list[str] | None = None, note: str = "",
             checklist: list[str] | None = None, due_date: str | None = None, remind_time: str | None = None,
             remind_urgent: bool | None = None, remind_date: str | None = None) -> dict:
    items = [{"title": t, "done": False} for t in checklist or []]
    return _todo_out(rm.save_todo(None, title=title, horizon=horizon, tags=tags or [], note=note, source="telegram",
                                  items=items, due_date=due_date, remind_time=remind_time, remind_date=remind_date,
                                  remind_urgent=remind_urgent, user_id=user_id))


@registry.tool(
    name="update_todo",
    description="Cambia un ToDo por su id: marcarlo como hecho (o deshacerlo), cambiar título, nota, etiquetas o "
                "etiqueta temporal (recalcula la fecha límite desde hoy), gestionar su lista de control o borrarlo. "
                "Busca el id con list_todos (también da los id de la lista de control). Un elemento con linked_id es "
                "otro ToDo: al marcarlo se completa ese ToDo, y al revés.",
    parameters={
        "type": "object",
        "properties": {
            "todo_id": {"type": "integer"},
            "done": {"type": "boolean", "description": "true = hecho, false = pendiente otra vez."},
            "title": {"type": "string"},
            "horizon": _HORIZON_PARAM,
            "tags": {"type": "array", "items": {"type": "string"}, "description": "Sustituye todas las etiquetas."},
            "note": {"type": "string"},
            "due_date": _DUE_PARAM,
            "remind_time": _REMIND_PARAM,
            "remind_date": _REMIND_DATE_PARAM,
            "remind_urgent": _URGENT_PARAM,
            "add_items": {"type": "array", "items": {"type": "string"}, "description": "Añade a la lista de control."},
            "check_items": {"type": "array", "items": {"type": "integer"}, "description": "Marca como hechos (ids)."},
            "uncheck_items": {"type": "array", "items": {"type": "integer"}, "description": "Desmarca (ids)."},
            "remove_items": {"type": "array", "items": {"type": "integer"}, "description": "Quita de la lista (ids)."},
            "link_todos": {"type": "array", "items": {"type": "integer"}, "description": "Añade otros ToDos que ya "
                           "existen (ids de ToDo) como elementos de su lista de control. Solo si lo pide."},
            "delete": {"type": "boolean", "description": "true = borrarlo."},
        },
        "required": ["todo_id"],
    },
    access="write",
)
def update_todo(user_id: str, todo_id: int, done: bool | None = None, title: str | None = None,
                horizon: str | None = None, tags: list[str] | None = None, note: str | None = None,
                add_items: list[str] | None = None, check_items: list[int] | None = None,
                uncheck_items: list[int] | None = None, remove_items: list[int] | None = None,
                due_date: str | None = None, remind_time: str | None = None, remind_urgent: bool | None = None,
                delete: bool = False, remind_date: str | None = None, link_todos: list[int] | None = None) -> dict:
    if delete:
        lg.delete_todo(todo_id)
        return {"deleted": todo_id}
    todo = lg.get_todo(todo_id)
    items = None
    linked_done: dict[int, bool] = {}
    if add_items or check_items or uncheck_items or remove_items or link_todos:
        check, uncheck, remove = set(check_items or []), set(uncheck_items or []), set(remove_items or [])
        items = [{**it, "done": (it["done"] or it["id"] in check) and it["id"] not in uncheck}
                 for it in todo["items"] if it["id"] not in remove]
        linked_done = {it["linked_id"]: it["id"] in check for it in todo["items"]
                       if it["linked_id"] and it["id"] in check | uncheck and it["id"] not in remove}
        items += [{"title": t, "done": False} for t in add_items or []]
        items += [{"title": lg.get_todo(i)["title"], "done": False, "linked_id": i} for i in link_todos or []]
    if items is not None or any(v is not None for v in (title, horizon, tags, note, due_date, remind_time, remind_date, remind_urgent)):
        todo = rm.save_todo(todo_id, title=title, horizon=horizon, tags=tags, note=note, items=items,
                            due_date=due_date, remind_time=remind_time, remind_date=remind_date,
                            remind_urgent=remind_urgent, source="telegram", user_id=user_id)
    for linked_id, value in linked_done.items():
        rm.set_todo_done(linked_id, value)
    todo = lg.get_todo(todo_id)
    if done is not None:
        todo = rm.set_todo_done(todo_id, done)
    return _todo_out(todo)


@registry.tool(
    name="list_goals",
    description="Lista los Objetivos del usuario (cosas que quiere hacer, no obligatorias), con fecha objetivo, "
                "progreso e hitos si los tienen.",
)
def list_goals(user_id: str) -> dict:
    return {"goals": [_goal_out(g) for g in lg.list_goals()]}


@registry.tool(
    name="save_goal",
    description="Crea un Objetivo (sin goal_id) o cambia uno existente. Todo es opcional salvo el título al crear. "
                "Para hitos: add_milestones añade al final; complete_milestones marca hechos por id. "
                "progress es un porcentaje manual 0-100 (si no se pone, se calcula con los hitos).",
    parameters={
        "type": "object",
        "properties": {
            "goal_id": {"type": "integer", "description": "Vacío = crear uno nuevo."},
            "title": {"type": "string"},
            "note": {"type": "string"},
            "target_date": {"type": "string", "description": "Fecha objetivo YYYY-MM-DD (opcional)."},
            "progress": {"type": "integer", "minimum": 0, "maximum": 100},
            "add_milestones": {"type": "array", "items": {"type": "string"}},
            "complete_milestones": {"type": "array", "items": {"type": "integer"}},
            "done": {"type": "boolean", "description": "true = objetivo cumplido."},
            "delete": {"type": "boolean"},
        },
    },
    access="write",
)
def save_goal(user_id: str, goal_id: int | None = None, title: str | None = None, note: str | None = None,
              target_date: str | None = None, progress: int | None = None, add_milestones: list[str] | None = None,
              complete_milestones: list[int] | None = None, done: bool | None = None, delete: bool = False) -> dict:
    if goal_id is not None and delete:
        lg.delete_goal(goal_id)
        return {"deleted": goal_id}
    milestones = None
    if add_milestones or complete_milestones:
        current = lg.get_goal(goal_id)["milestones"] if goal_id is not None else []
        finished = set(complete_milestones or [])
        milestones = [{**m, "done": m["done"] or m["id"] in finished} for m in current]
        milestones += [{"title": t, "done": False} for t in add_milestones or []]
    kwargs: dict[str, Any] = {"title": title, "note": note, "milestones": milestones}
    if target_date is not None:
        kwargs["target_date"] = target_date
    if progress is not None:
        kwargs["progress"] = progress
    goal = lg.save_goal(goal_id, **kwargs)
    if done is not None:
        goal = lg.set_goal_done(goal["id"], done)
    return _goal_out(goal)


def authorize(user_id: str, tool: Tool, args: dict[str, Any]) -> None:
    lg.require_user(user_id)


def visible(user_id: str, tool: Tool) -> bool:
    return user_id in config.USER_IDS


def _reminder_out(r: dict) -> dict:
    return {"id": r["id"], "text": r["text"] or None, "when": rm.when_text(r["next_at"]),
            "urgent": r["urgent"], "esperando_confirmacion": r["waiting"], "aplazado": r["snoozed"],
            "next_at": r["next_at"], "repeat": r["repeat_label"],
            "todo": r["todo"]["title"] if r["todo"] else None, "todo_id": r["todo_id"]}


_AT_PARAM = {"type": "string", "description": "Día y hora local del (primer) aviso: 'YYYY-MM-DD HH:MM'. "
                                               "Usa las referencias de fechas del prompt."}
_REPEAT_PARAM = {"type": "string", "enum": list(rm.REPEATS),
                 "description": "none (una vez, por defecto), daily, weekdays (lunes a viernes), weekly, monthly o yearly."}


@registry.tool(
    name="add_reminder",
    description="Programa un aviso por Telegram a un día y hora concretos (una vez o repetido). Úsalo cuando pida "
                "'recuérdame / avísame' con hora o día concretos. Puede ir ligado a un ToDo (todo_id): el aviso lleva "
                "un botón para marcarlo como hecho.",
    parameters={
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "Qué recordar. Opcional si va ligado a un ToDo."},
            "at": _AT_PARAM,
            "repeat": _REPEAT_PARAM,
            "todo_id": {"type": "integer", "description": "ToDo al que va ligado (opcional)."},
            "urgent": _URGENT_PARAM,
        },
        "required": ["at"],
    },
    access="write",
)
def add_reminder(user_id: str, at: str, text: str = "", repeat: str = "none", todo_id: int | None = None,
                 urgent: bool = False) -> dict:
    return _reminder_out(rm.save_reminder(None, user_id=user_id, text=text, at=at, repeat=repeat,
                                          todo_id=todo_id, source="telegram", urgent=urgent))


@registry.tool(
    name="list_reminders",
    description="Lista los avisos pendientes (con su id, cuándo y si se repiten), los urgentes sin confirmar y los "
                "enviados en las últimas 12 horas, por si quiere aplazarlos.",
    parameters={"type": "object", "properties": {}},
)
def list_reminders(user_id: str) -> list[dict]:
    return [_reminder_out(r) for r in rm.list_reminders() if r["active"] or rm.recently_sent(r)]


@registry.tool(
    name="update_reminder",
    description="Cambia o borra un aviso por su id (búscalo con list_reminders): texto, día y hora, repetición.",
    parameters={
        "type": "object",
        "properties": {
            "reminder_id": {"type": "integer"},
            "text": {"type": "string"},
            "at": _AT_PARAM,
            "repeat": _REPEAT_PARAM,
            "urgent": _URGENT_PARAM,
            "delete": {"type": "boolean", "description": "true = borrarlo."},
        },
        "required": ["reminder_id"],
    },
    access="write",
)
def update_reminder(user_id: str, reminder_id: int, text: str | None = None, at: str | None = None,
                    repeat: str | None = None, urgent: bool | None = None, delete: bool = False) -> dict:
    if delete:
        rm.delete_reminder(reminder_id)
        return {"deleted": reminder_id}
    return _reminder_out(rm.save_reminder(reminder_id, user_id=user_id, text=text, at=at, repeat=repeat,
                                          urgent=urgent))


@registry.tool(
    name="ack_reminder",
    description="Confirma un aviso urgente para que deje de repetirse (p. ej. 'ya lo he visto', 'para de avisarme').",
    parameters={"type": "object", "properties": {"reminder_id": {"type": "integer"}}, "required": ["reminder_id"]},
    access="write",
)
def ack_reminder(user_id: str, reminder_id: int) -> dict:
    return _reminder_out(rm.ack_reminder(reminder_id))


@registry.tool(
    name="snooze_reminder",
    description="Aplaza un aviso ya enviado o urgente que sigue insistiendo ('aplázalo una hora', 'recuérdamelo luego', "
                "'pásalo a mañana'): deja de insistir y vuelve a avisar a esa hora. Busca el id con list_reminders. "
                "Indica solo una opción: minutes, at o tomorrow_at. No cambia la repetición ni la fecha del ToDo.",
    parameters={
        "type": "object",
        "properties": {
            "reminder_id": {"type": "integer"},
            "minutes": {"type": "integer", "minimum": 1, "description": "Dentro de cuántos minutos."},
            "at": {"type": "string", "description": "Día y hora local: 'YYYY-MM-DD HH:MM'."},
            "tomorrow_at": {"type": "string", "description": "Mañana a esta hora: 'HH:MM'."},
        },
        "required": ["reminder_id"],
    },
    access="write",
)
def snooze_reminder(user_id: str, reminder_id: int, minutes: int | None = None, at: str | None = None,
                    tomorrow_at: str | None = None) -> dict:
    r = rm.snooze_reminder(reminder_id, minutes=minutes, at=at, tomorrow_at=tomorrow_at)
    # button_text y button_pending son para el bot: qué escribir en el mensaje, y que el aviso sigue pendiente.
    return {**_reminder_out(r), "button_text": f"💤 Aplazado: {rm.when_text(r['next_at'])}", "button_pending": True}


def _person_out(p: dict, with_note: bool = True) -> dict:
    """with_note False: solo dice si tiene notas, para no mandar al LLM las de toda la gente."""
    note = {"note": p["note"] or None} if with_note else {"has_note": bool(p["note"])}
    return {"id": p["id"], "name": p["name"], "age": p["age"], "birth_year": p["birth_year"],
            "dates": [{"kind": d["kind"], "next": d["next"], "days_left": d["days_left"], "turns": d["turns"],
                       "greeted": d["greeted"]} for d in p["dates"]],
            "early_notice": pp.MARGINS.get(p["margin"]), "gift_ideas": p["ideas"] or None, **note}


@registry.tool(
    name="list_birthdays",
    description="Cumpleaños (birthday) y santos (saint) de la gente del usuario, por orden de la próxima fecha, con "
                "la edad si se sabe, los días que faltan, las ideas de regalo y, si se busca por nombre, sus notas (dónde "
                "vive u otros datos). Úsalo para '¿cuándo es el cumple de X?', '¿qué cumples hay este mes?', "
                "'¿en qué piso vive X?' o para buscar el id antes de cambiar uno.",
    parameters={
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "Solo quien contenga este nombre (opcional)."},
            "month": {"type": "integer", "minimum": 1, "maximum": 12, "description": "Solo ese mes (opcional)."},
            "limit": {"type": "integer", "minimum": 1, "maximum": 200, "description": "Cuántas personas (10 si no se indica)."},
        },
    },
)
def list_birthdays(user_id: str, name: str = "", month: int | None = None, limit: int = 10) -> dict:
    people = [p for p in pp.list_people() if pp._fold(name) in pp._fold(p["name"])]
    if month:
        people = [p for p in people if any(int(d["day"][:2]) == month for d in p["dates"])]
    shown = people if month or name else people[:limit]
    return {"today": lg.today().isoformat(), "total": len(people), "people": [_person_out(p, bool(name)) for p in shown]}


@registry.tool(
    name="save_birthday",
    description="Apunta un cumpleaños o un santo (sin person_id) o cambia el de alguien: nombre, días, edad o año, "
                "aviso con margen, ideas de regalo, notas sobre la persona (dónde vive, etc.), o borrarlo. "
                "Si la persona ya existe (míralo con list_birthdays), usa su person_id. El mismo día siempre se le avisa por Telegram: no crees además un aviso.",
    parameters={
        "type": "object",
        "properties": {
            "person_id": {"type": "integer", "description": "Vacío = persona nueva."},
            "name": {"type": "string"},
            "birthday": {"type": "string", "description": "Día del cumpleaños, 'MM-DD'."},
            "saint": {"type": "string", "description": "Día del santo, 'MM-DD'."},
            "birth_year": {"type": "integer", "description": "Año de nacimiento, si lo dice."},
            "age": {"type": "integer", "description": "Edad que tiene hoy, si la dice en vez del año."},
            "early_notice": {"type": "string", "enum": ["none", *pp.MARGINS],
                             "description": "Aviso con margen, además del del día: 3d, 1w, 2w, 1m o none. Solo si lo pide."},
            "add_ideas": {"type": "array", "items": {"type": "string"}, "description": "Ideas de regalo que añadir."},
            "add_note": {"type": "string", "description": "Dato que añadir a sus notas, sin tocar lo que ya hay."},
            "note": {"type": "string", "description": "Sustituye TODAS sus notas ('' las borra). Solo para corregir o quitar "
                                                      "algo: mira antes las que tiene y conserva el resto."},
            "delete": {"type": "boolean", "description": "true = borrar a la persona y sus fechas."},
        },
    },
    access="write",
)
def save_birthday(user_id: str, person_id: int | None = None, name: str | None = None, birthday: str | None = None,
                  saint: str | None = None, birth_year: int | None = None, age: int | None = None,
                  early_notice: str | None = None, add_ideas: list[str] | None = None, add_note: str = "",
                  note: str | None = None, delete: bool = False) -> dict:
    if person_id is not None and delete:
        pp.delete_person(person_id)
        return {"deleted": person_id}
    changes: dict[str, Any] = {k: v for k, v in (("name", name), ("birthday", birthday), ("saint", saint),
                                                 ("birth_year", birth_year), ("age", age)) if v}
    if early_notice:
        changes["margin"] = None if early_notice == "none" else early_notice
    current = pp.get_person(person_id) if person_id is not None else {"ideas": [], "note": ""}
    if note is not None or add_note.strip():
        text = "\n".join(t for t in ((current["note"] if note is None else note).strip(), add_note.strip()) if t)
        if len(text) > 4000:
            raise ServiceError("invalid_arguments", "Las notas son demasiado largas (máximo 4000 caracteres).", 422)
        changes["note"] = text
    if add_ideas:
        changes["ideas"] = current["ideas"] + [{"title": t, "done": False} for t in add_ideas]
    return _person_out(pp.save_person(person_id, **changes))


@registry.tool(
    name="greet_person",
    description="Marca que el usuario ya ha felicitado a alguien por su cumpleaños o su santo, para no recordárselo más.",
    parameters={
        "type": "object",
        "properties": {
            "person_id": {"type": "integer"},
            "day": {"type": "string", "description": "Día celebrado, YYYY-MM-DD (hoy si no se indica)."},
        },
        "required": ["person_id"],
    },
    access="write",
)
def greet_person(user_id: str, person_id: int, day: str | None = None) -> dict:
    return _person_out(pp.greet(person_id, day))


def prompt_context(user_id: str) -> str:
    if user_id not in config.USER_IDS:
        return ""
    tags = [t["name"] for t in lg.store.tags()]
    return (
        "Además de MeisterTask, el usuario lleva ToDos y Objetivos propios. "
        "ToDos: cosas que tiene que hacer, pequeñas o sin prisa, que no merecen una tarea de MeisterTask; cada uno "
        "tiene una etiqueta temporal (hoy, mañana, próximos 3 días, esta semana, este mes, fecha concreta o largo plazo) "
        "y etiquetas libres. Si dice un día concreto ('el 15 de enero', 'el jueves'), usa horizon date con due_date; "
        "si además da una hora, pásala en remind_time y le llegará un aviso ese día a esa hora. "
        "El aviso es opcional y vale con cualquier plazo; no lo pongas si no lo pide. "
        "Objetivos: cosas que quiere hacer pero no está obligado. "
        "Si pide 'apunta / recuérdame X' sin mencionar MeisterTask ni un proyecto, usa add_todo. "
        "Si pide que le avises a un día y hora concretos ('recuérdame mañana a las 9…', 'avísame cada lunes…'), "
        "usa add_reminder; si es algo por hacer, puedes crear también el ToDo y ligar el aviso con todo_id. "
        "Los cumpleaños y santos van con list_birthdays y save_birthday, no como avisos, ToDos ni tareas de MeisterTask. "
        "Ahí están también las notas de cada persona (en qué piso vive, por ejemplo). "
        f"Si al apuntar un ToDo no dice cuándo, usa horizon {st.get()['default_horizon']}. "
        + (f"Etiquetas que ya usa: {', '.join(tags)}." if tags else "")
    )
