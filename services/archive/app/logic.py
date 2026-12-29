"""Reglas del Archivo: qué se puede guardar en cada campo. Solo el nombre de la ficha es obligatorio."""

from __future__ import annotations

import math
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

from svc_common import ServiceError

from . import config
from .db import Store

KINDS = {"text": "Texto", "long": "Texto largo", "number": "Número", "choice": "Opciones", "link": "Enlace",
         "date": "Fecha", "list": "Lista para marcar"}
MAX_COLLECTIONS, MAX_FIELDS, MAX_OPTIONS, MAX_TAGS, MAX_ITEMS = 30, 30, 60, 20, 200
_ICON = re.compile(r"^[a-z][a-z-]{0,30}$")


def _field(name: str, kind: str, *options: str) -> dict:
    return {"name": name, "kind": kind, "options": list(options)}


# Con lo que empieza una base nueva; después se cambia todo desde Ajustes.
DEFAULTS = [
    {"name": "Restaurantes", "icon": "restaurant", "todo_label": "Por probar", "done_label": "He ido", "fields": [
        _field("Ciudad", "choice"), _field("Cocina", "choice"), _field("Precio", "choice", "€", "€€", "€€€"), _field("Mapa", "link")]},
    {"name": "Pelis y series", "icon": "movie", "todo_label": "Por ver", "done_label": "Vistas", "fields": [
        _field("Tipo", "choice", "Película", "Serie", "Documental"), _field("Dónde verla", "choice"),
        _field("Recomendada por", "text"), _field("Enlace", "link")]},
    {"name": "Libros", "icon": "book", "todo_label": "Por leer", "done_label": "Leídos", "fields": [
        _field("Autor", "text"), _field("Género", "choice"), _field("Recomendado por", "text"), _field("Enlace", "link")]},
    {"name": "Recetas", "icon": "soup", "todo_label": "Por probar", "done_label": "Hechas", "fields": [
        _field("Tipo", "choice", "Cuchara", "Ensaladas", "Pescados", "Carnes", "Verduras"), _field("Minutos", "number"),
        _field("Raciones", "number"), _field("Ingredientes", "list"), _field("Pasos", "long"), _field("Enlace", "link")]},
    {"name": "Viajes", "icon": "plane", "todo_label": "Ideas y próximos", "done_label": "Hechos", "holds": 1, "fields": [
        _field("Desde", "date"), _field("Hasta", "date"), _field("Con quién", "text"), _field("Transporte y reservas", "long"),
        _field("Día a día", "long"), _field("Equipaje", "list"), _field("Gastos", "long")]},
    {"name": "Planes", "icon": "ticket", "todo_label": "Pendientes", "done_label": "Hechos", "fields": [
        _field("Tipo", "choice", "Museo", "Concierto", "Lugar", "Excursión"), _field("Ciudad", "choice"),
        _field("Hasta el día", "date"), _field("Enlace", "link")]},
]

store = Store(config.DB_FILE, DEFAULTS)


def require_user(user_id: str) -> None:
    if user_id not in config.USER_IDS:
        raise ServiceError("forbidden", "No tienes acceso al Archivo.", 403)


def today() -> date:
    return datetime.now(ZoneInfo(config.TIMEZONE)).date()


def _bad(text: str) -> ServiceError:
    return ServiceError("invalid_arguments", text, 422)


def _line(value, limit: int, what: str, required: bool = False) -> str:
    text = " ".join(str(value or "").split())
    if required and not text:
        raise _bad(f"Falta {what}.")
    if len(text) > limit:
        raise _bad(f"Demasiado largo: {what} (máx. {limit}).")
    return text


def _unique(values, limit: int, size: int, what: str) -> list[str]:
    """Sin vacíos ni repetidos (sin contar mayúsculas)."""
    if not isinstance(values, list):
        raise _bad(f"No es una lista: {what}.")
    out: dict[str, str] = {}
    for v in values:
        if text := _line(v, size, what):
            out.setdefault(text.casefold(), text)
    if len(out) > limit:
        raise _bad(f"Demasiados elementos: {what} (máx. {limit}).")
    return list(out.values())


def _day(value, what: str) -> str:
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        raise _bad(f"Fecha no válida: {what}.") from None


# --- Colecciones --------------------------------------------------------------------------------

def get_collection(collection_id: int) -> dict:
    found = next((c for c in store.collections() if c["id"] == collection_id), None)
    if not found:
        raise ServiceError("not_found", "Esa colección no existe.", 404)
    return found


def save_collection(collection_id: int | None, **changes) -> dict:
    """Crea (sin id) o cambia lo enviado. fields es la lista completa, en orden; de los que ya existen no cambia el tipo."""
    current = get_collection(collection_id) if collection_id is not None else None
    others = [c for c in store.collections() if c["id"] != collection_id]
    values: dict = {}
    if current is None or "name" in changes:
        values["name"] = _line(changes.get("name"), 40, "el nombre", required=True)
        if any(c["name"].casefold() == values["name"].casefold() for c in others):
            raise _bad(f"Ya hay una colección llamada «{values['name']}».")
    if current is None and len(others) >= MAX_COLLECTIONS:
        raise _bad(f"Como mucho, {MAX_COLLECTIONS} colecciones.")
    if "icon" in changes:
        if not _ICON.match(changes["icon"] or ""):
            raise _bad("Icono no válido.")
        values["icon"] = changes["icon"]
    for key, what in (("todo_label", "el nombre de lo pendiente"), ("done_label", "el nombre de lo hecho")):
        if key in changes:
            values[key] = _line(changes[key], 24, what, required=True)
    if "holds" in changes:
        values["holds"] = int(bool(changes["holds"]))
    fields = _clean_fields(changes["fields"], current) if changes.get("fields") is not None else None
    return get_collection(store.save_collection(collection_id, values, fields))


def _clean_fields(raw: list[dict], current: dict | None) -> list[dict]:
    if len(raw) > MAX_FIELDS:
        raise _bad(f"Como mucho, {MAX_FIELDS} campos.")
    known = {f["id"]: f for f in (current or {}).get("fields", [])}
    out, names = [], set()
    for f in raw:
        name = _line(f.get("name"), 40, "el nombre del campo", required=True)
        if name.casefold() in names:
            raise _bad(f"Hay dos campos llamados «{name}».")
        names.add(name.casefold())
        old = known.pop(f["id"], None) if f.get("id") is not None else None
        if f.get("id") is not None and old is None:
            raise _bad(f"El campo «{name}» no es de esta colección.")
        kind = old["kind"] if old else f.get("kind")
        if kind not in KINDS:
            raise _bad(f"Tipo de campo no válido: {kind}.")
        options = _unique(f.get("options") or [], MAX_OPTIONS, 60, f"las opciones de «{name}»") if kind == "choice" else []
        out.append({"id": old["id"] if old else None, "name": name, "kind": kind, "options": options})
    return out


def order_collections(ids: list[int]) -> list[dict]:
    if sorted(ids) != sorted(c["id"] for c in store.collections()):
        raise _bad("El orden debe tener todas las colecciones.")
    store.order_collections(ids)
    return store.collections()


def delete_collection(collection_id: int) -> None:
    get_collection(collection_id)
    store.delete_collection(collection_id)


# --- Fichas -------------------------------------------------------------------------------------

def get_entry(entry_id: int) -> dict:
    found = store.entries(entry_id)
    if not found:
        raise ServiceError("not_found", "Esa ficha no existe.", 404)
    return found[0]


def _value(field: dict, value):
    """El valor listo para guardar, o None si queda vacío."""
    name, kind = f"«{field['name']}»", field["kind"]
    if value is None or value == "" or value == []:
        return None
    if kind in ("text", "choice"):
        return _line(value, 400 if kind == "text" else 60, name) or None
    if kind == "long":
        text = str(value).strip()
        if len(text) > 20_000:
            raise _bad(f"Demasiado largo: {name}.")
        return text or None
    if kind == "number":
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise _bad(f"No es un número: {name}.") from None
        if not math.isfinite(number) or abs(number) > 1e12:
            raise _bad(f"Número no válido: {name}.")
        return int(number) if number.is_integer() else round(number, 2)
    if kind == "date":
        return _day(value, name)
    if kind == "link":
        url = str(value).strip()
        if not re.match(r"^https?://\S+$", url) or len(url) > 2000:
            raise _bad(f"No es un enlace válido: {name}.")
        return url
    if not isinstance(value, list) or len(value) > MAX_ITEMS or not all(isinstance(i, dict) for i in value):
        raise _bad(f"Lista no válida: {name}.")
    items = [{"title": _line(i.get("title"), 300, name), "done": bool(i.get("done"))} for i in value]
    return [i for i in items if i["title"]] or None


def _parent(parent_id: int | None, entry_id: int | None, collection: dict) -> int | None:
    if parent_id is None:
        return None
    parent = get_entry(parent_id)
    if parent["id"] == entry_id or collection["holds"] or not get_collection(parent["collection_id"])["holds"]:
        raise _bad("Esa ficha no puede agrupar a esta.")
    return parent["id"]


def save_entry(entry_id: int | None, **changes) -> dict:
    """Crea (sin id, con collection_id) o cambia lo enviado. values: solo los campos que cambian; vacío = quitarlo."""
    current = get_entry(entry_id) if entry_id is not None else None
    if current is None and changes.get("collection_id") is None:
        raise _bad("Falta la colección.")
    collection = get_collection(current["collection_id"] if current else changes["collection_id"])
    fields: dict = {} if current else {"collection_id": collection["id"]}
    if current is None or "title" in changes:
        fields["title"] = _line(changes.get("title"), 200, "el nombre", required=True)
    if "note" in changes:
        fields["note"] = (changes["note"] or "").strip()
    if "tags" in changes:
        fields["tags"] = _unique([str(t).lstrip("# ") for t in changes["tags"] or []], MAX_TAGS, 40, "las etiquetas")
    if "done" in changes:
        fields["done"] = int(bool(changes["done"]))
    if "parent_id" in changes:
        fields["parent_id"] = _parent(changes["parent_id"], entry_id, collection)
    if changes.get("source_ref"):
        fields["source_ref"] = changes["source_ref"]
    new_options: dict[int, list[str]] = {}
    if changes.get("values"):
        known = {str(f["id"]): f for f in collection["fields"]}
        values = dict(current["values"]) if current else {}
        for key, raw in changes["values"].items():
            field = known.get(str(key))
            if field is None:
                raise _bad("Ese campo ya no existe en la colección.")
            value = _value(field, raw)
            if value is None:
                values.pop(str(key), None)
                continue
            if field["kind"] == "choice":   # una opción nueva se queda para la próxima vez
                same = next((o for o in field["options"] if o.casefold() == value.casefold()), None)
                value = same or value
                if same is None and len(field["options"]) < MAX_OPTIONS:
                    new_options[field["id"]] = [*field["options"], value]
            values[str(key)] = value
        fields["values"] = values
    saved = store.save_entry(entry_id, fields)
    for field_id, options in new_options.items():
        store.set_options(field_id, options)
    return get_entry(saved)


def delete_entry(entry_id: int) -> None:
    get_entry(entry_id)
    store.delete_entry(entry_id)


def save_visit(entry_id: int, visit_id: int | None, **changes) -> dict:
    """Una vez que se ha ido, visto o hecho; todo es opcional. La primera marca la ficha como hecha."""
    entry = get_entry(entry_id)
    if visit_id is not None and all(v["id"] != visit_id for v in entry["visits"]):
        raise ServiceError("not_found", "Esa vez ya no existe.", 404)
    fields: dict = {}
    if "day" in changes:
        fields["day"] = _day(changes["day"], "el día") if changes["day"] else None
        if fields["day"] and fields["day"] > today().isoformat():
            raise _bad("Ese día todavía no ha llegado.")
    if "rating" in changes:
        rating = changes["rating"]
        if rating is not None and not 1 <= rating <= 10:
            raise _bad("La nota va del 1 al 10.")
        fields["rating"] = rating
    if "who" in changes:
        fields["who"] = _unique(changes["who"] or [], 30, 100, "con quién")
    if "comment" in changes:
        fields["comment"] = (changes["comment"] or "").strip()
    store.save_visit(visit_id, entry_id, fields)
    return get_entry(entry_id)


def delete_visit(entry_id: int, visit_id: int) -> dict:
    """Quita una vez. La ficha sigue como hecha: se cambia aparte."""
    if all(v["id"] != visit_id for v in get_entry(entry_id)["visits"]):
        raise ServiceError("not_found", "Esa vez ya no existe.", 404)
    store.delete_visit(visit_id)
    return get_entry(entry_id)


def overview() -> dict:
    """Todo de una vez: son pocas fichas, y así la web navega, filtra y busca sin esperar."""
    return {"today": today().isoformat(), "kinds": KINDS, "collections": store.collections(), "entries": store.entries()}
