"""Cumpleaños y santos: personas, sus fechas, ideas de regalo y los avisos por Telegram.

Un tipo de aviso aparte de los normales. El mismo día a las 00:00 se avisa siempre, con un botón por persona;
si no se pulsa, se recuerda una sola vez a las 18:00. El aviso con margen (3 días a 1 mes antes, a las 10:00)
solo va en quien se active y solo recuerda la fecha, sin hablar de regalos.
"""

from __future__ import annotations

import calendar
import logging
import unicodedata
from datetime import date, datetime, time, timedelta

from svc_common import ServiceError

from . import config
from . import logic as lg
from . import reminders as rm

logger = logging.getLogger(__name__)

KINDS = {"birthday": "🎂", "saint": "⛪"}
# Aviso con margen: cómo se elige y cómo se dice en el mensaje.
MARGINS = {"3d": "3 días antes", "1w": "1 semana antes", "2w": "2 semanas antes", "1m": "1 mes antes"}
_MARGIN_TEXT = {"3d": "En 3 días", "1w": "En una semana", "2w": "En dos semanas", "1m": "En un mes"}
_MARGIN_DAYS = {"3d": 3, "1w": 7, "2w": 14}
DAY_AT, AGAIN_AT, MARGIN_AT = time(0, 0), time(18, 0), time(10, 0)
MAX_BUTTONS = 8   # los que admite /notify en un mensaje
_WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
_MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
           "noviembre", "diciembre"]


# --- Fechas y edad ----------------------------------------------------------------------------

def _bad(text: str) -> ServiceError:
    return ServiceError("invalid_arguments", text, 422)


def clean_day(value: str) -> str:
    """'MM-DD' válido (el 29 de febrero también)."""
    try:
        d = datetime.strptime(f"2024-{value.strip()}", "%Y-%m-%d")   # 2024 es bisiesto
    except (ValueError, AttributeError):
        raise _bad("El día debe ser 'MM-DD', por ejemplo 01-06.")
    return d.strftime("%m-%d")


def occurrence(day: str, year: int) -> date:
    """Ese día en un año; el 29 de febrero pasa al 28 si no es bisiesto."""
    month, d = int(day[:2]), int(day[3:])
    return date(year, month, min(d, calendar.monthrange(year, month)[1]))


def next_occurrence(day: str, today: date) -> date:
    this = occurrence(day, today.year)
    return this if this >= today else occurrence(day, today.year + 1)


def margin_date(occ: date, margin: str) -> date:
    if margin in _MARGIN_DAYS:
        return occ - timedelta(days=_MARGIN_DAYS[margin])
    year, month = (occ.year, occ.month - 1) if occ.month > 1 else (occ.year - 1, 12)
    return date(year, month, min(occ.day, calendar.monthrange(year, month)[1]))


def year_from_age(day: str, age: int, today: date) -> int:
    """Año de nacimiento de quien hoy tiene `age` años (depende de si ya ha cumplido este año)."""
    return today.year - age - (0 if occurrence(day, today.year) <= today else 1)


# --- Personas ---------------------------------------------------------------------------------

def _fold(name: str) -> str:
    text = unicodedata.normalize("NFD", " ".join(name.split()).lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def _describe(p: dict, today: date) -> dict:
    dates = []
    age = None
    for d in p["dates"]:
        occ = next_occurrence(d["day"], today)
        turns = None
        if d["kind"] == "birthday" and p["birth_year"]:
            turns = occ.year - p["birth_year"] if occ.year > p["birth_year"] else None
            age = max(occ.year - p["birth_year"] - (0 if occ == today else 1), 0)
        dates.append({"id": d["id"], "kind": d["kind"], "day": d["day"], "next": occ.isoformat(),
                      "days_left": (occ - today).days, "turns": turns,
                      "greeted": d["greeted_on"] == occ.isoformat()})
    return {"id": p["id"], "name": p["name"], "birth_year": p["birth_year"], "age": age, "margin": p["margin"],
            "dates": sorted(dates, key=lambda d: (d["days_left"], d["kind"])), "ideas": p["ideas"],
            "note": p["note"]}


def list_people() -> list[dict]:
    """Todas, primero la que tiene la próxima fecha."""
    today = lg.today()
    people = [_describe(p, today) for p in lg.store.people()]
    return sorted(people, key=lambda p: (p["dates"][0]["days_left"] if p["dates"] else 999, _fold(p["name"])))


def _raw(person_id: int) -> dict:
    found = lg.store.people(person_id)
    if not found:
        raise ServiceError("not_found", f"No existe la persona {person_id}.", 404)
    return found[0]


def get_person(person_id: int) -> dict:
    return _describe(_raw(person_id), lg.today())


def save_person(person_id: int | None, **changes) -> dict:
    """Crea (sin id) o cambia los campos enviados: name, birthday y saint ('MM-DD' o None para quitarlos),
    birth_year o age, margin, note e ideas (lista completa). Debe quedar al menos una fecha."""
    current = _raw(person_id) if person_id is not None else None
    today = lg.today()
    fields: dict = {}
    if "name" in changes or current is None:
        fields["name"] = " ".join((changes.get("name") or "").split())
        if not fields["name"]:
            raise _bad("Falta el nombre.")

    days = {d["kind"]: d["day"] for d in current["dates"]} if current else {}
    dates = {kind: clean_day(changes[kind]) if changes[kind] else None for kind in KINDS if kind in changes}
    final = {**days, **dates}
    if not any(final.values()):
        raise _bad("Pon al menos el día del cumpleaños o del santo.")

    if changes.get("age") is not None:
        if not final.get("birthday"):
            raise _bad("Para calcular el año a partir de la edad hace falta el día del cumpleaños.")
        fields["birth_year"] = year_from_age(final["birthday"], int(changes["age"]), today)
    elif "birth_year" in changes:
        fields["birth_year"] = changes["birth_year"]
    year = fields.get("birth_year")
    if year is not None and not today.year - 130 <= year <= today.year:
        raise _bad("La edad o el año de nacimiento no parecen correctos.")

    if "margin" in changes:
        if changes["margin"] and changes["margin"] not in MARGINS:
            raise _bad(f"Margen desconocido. Usa: {', '.join(MARGINS)}.")
        fields["margin"] = changes["margin"] or None

    if "note" in changes:
        fields["note"] = (changes["note"] or "").strip()

    ideas = changes.get("ideas")
    if ideas is not None:
        ideas = [{**i, "title": i["title"].strip()} for i in ideas if i["title"].strip()]
    # Lo que se apunta tarde no se avisa con retraso: solo cuentan los avisos posteriores a guardar.
    rearm = "margin" in fields and fields["margin"] != (current or {}).get("margin")
    new_id = lg.store.save_person(person_id, fields, dates, ideas, rm.now_local().strftime(rm.FMT), rearm)
    return get_person(new_id)


def delete_person(person_id: int) -> None:
    _raw(person_id)
    lg.store.delete_person(person_id)


def greet(person_id: int, day: str | None = None) -> dict:
    """Marca como felicitada a la persona en `day` (hoy por defecto): ya no se le recuerda."""
    person = _raw(person_id)
    when = lg.today()
    if day:
        try:
            when = date.fromisoformat(day)
        except ValueError:
            raise _bad("El día debe ser 'YYYY-MM-DD'.")
    ids = [d["id"] for d in person["dates"] if occurrence(d["day"], when.year) == when]
    if not ids:
        raise _bad(f"{person['name']} no cumple años ni celebra su santo ese día.")
    lg.store.set_greeted(ids, when.isoformat())
    return get_person(person_id)


def import_people(entries: list[dict]) -> dict:
    """Alta de golpe, ya revisada en la web. `ref` identifica el origen: repetirla no duplica.
    Si ya hay alguien con ese nombre se le añade la fecha que no tenga, sin cambiar las suyas."""
    refs = lg.store.date_refs()
    by_name = {_fold(p["name"]): p for p in lg.store.people()}
    # Se valida todo antes de guardar nada, para no dejar la importación a medias.
    for e in entries:
        if not e["name"].strip() or not e["kinds"] or not set(e["kinds"]) <= set(KINDS):
            raise _bad(f"Faltan datos en «{e['name'].strip() or 'una fecha sin nombre'}».")
        clean_day(e["day"])
    added = skipped = 0
    now = rm.now_local().strftime(rm.FMT)
    for e in entries:
        existing = by_name.get(_fold(e["name"]))
        have = {d["kind"] for d in existing["dates"]} if existing else set()
        dates = {k: clean_day(e["day"]) for k in e["kinds"] if k not in have}
        if e["ref"] in refs or not dates:
            skipped += 1
            continue
        fields = {} if existing else {"name": " ".join(e["name"].split())}
        person_id = lg.store.save_person(existing["id"] if existing else None, fields, dates, None, now, False, e["ref"])
        by_name[_fold(e["name"])] = lg.store.people(person_id)[0]
        refs.add(e["ref"])
        added += 1
    return {"added": added, "skipped": skipped}


# --- Avisos -----------------------------------------------------------------------------------

def _line(e: dict) -> str:
    p, icon = e["person"], KINDS[e["kind"]]
    if e["kind"] == "saint":
        return f"{icon} Es el santo de {p['name']}"
    turns = e["occ"].year - p["birth_year"] if p["birth_year"] else 0
    return f"{icon} {p['name']} cumple {turns}" if turns > 0 else f"{icon} Es el cumpleaños de {p['name']}"


def _long(d: date) -> str:
    return f"el {_WEEKDAYS[d.weekday()]} {d.day} de {_MONTHS[d.month - 1]}"


def greet_buttons(events: list[dict]) -> list[dict]:
    """Un botón por persona (aunque le coincidan cumpleaños y santo)."""
    people = {e["person"]["id"]: e for e in events}
    return [{"text": "✅ Ya he felicitado" if len(people) == 1 else f"✅ Felicitado: {e['person']['name']}"[:40],
             "tool": "todos__greet_person", "args": {"person_id": pid, "day": e["occ"].isoformat()},
             "done_text": f"✅ {e['person']['name'][:100]}: ya has felicitado"} for pid, e in people.items()]


def _messages(stage: str, events: list[dict]) -> list[tuple[str, list[dict], list[dict]]]:
    """(texto, botones, avisos que cubre) de una tanda. Un solo mensaje salvo que no quepan los botones."""
    if stage == "margin":
        groups: dict = {}
        for e in events:
            groups.setdefault((e["occ"], e["person"]["margin"]), []).append(e)
        blocks = [f"📅 {_MARGIN_TEXT[m]}, {_long(occ)}:\n" + "\n".join(map(_line, es))
                  for (occ, m), es in sorted(groups.items(), key=lambda g: g[0][0])]
        return [("\n\n".join(blocks), [], events)]
    out = []
    ids = list(dict.fromkeys(e["person"]["id"] for e in events))
    for i in range(0, len(ids), MAX_BUTTONS):
        part = [e for e in events if e["person"]["id"] in ids[i:i + MAX_BUTTONS]]
        title = "Hoy:" if stage == "day" else "⏰ Aún no has marcado que has felicitado hoy:"
        out.append((f"{title}\n" + "\n".join(map(_line, part)), greet_buttons(part), part))
    return out


def pending(now: datetime) -> dict[str, list[dict]]:
    """Avisos que tocan ahora y no se han enviado, por tanda. Cada uno vale solo en su día."""
    today = now.date()
    sent = lg.store.person_notices((today - timedelta(days=1)).isoformat())
    out: dict[str, list[dict]] = {"day": [], "again": [], "margin": []}

    def due(d: dict, stage: str, occ: date, on: date, at: time) -> bool:
        when = datetime.combine(on, at)
        return (on == today and now >= when and when.strftime(rm.FMT) >= d["armed_at"]
                and (d["id"], occ.isoformat(), stage) not in sent)

    for p in lg.store.people():
        for d in p["dates"]:
            event = {"person": p, "date_id": d["id"], "kind": d["kind"]}
            occ = occurrence(d["day"], today.year)
            if due(d, "day", occ, occ, DAY_AT):
                out["day"].append({**event, "occ": occ})
            elif due(d, "again", occ, occ, AGAIN_AT) and d["greeted_on"] != occ.isoformat():
                out["again"].append({**event, "occ": occ})
            if p["margin"]:
                for year in (today.year, today.year + 1):
                    occ = occurrence(d["day"], year)
                    if due(d, "margin", occ, margin_date(occ, p["margin"]), MARGIN_AT):
                        out["margin"].append({**event, "occ": occ})
    return out


def tick(now: datetime | None = None, send=None) -> dict:
    """Envía lo que toca. Si falla, se reintenta en la siguiente vuelta mientras siga siendo ese día."""
    now = now or rm.now_local()
    send = send or rm._post_notify
    report = {"day": 0, "again": 0, "margin": 0, "failed": 0}
    for stage, events in pending(now).items():
        if not events:
            continue
        for text, buttons, part in _messages(stage, events):
            try:
                for user_id in sorted(config.USER_IDS):
                    send({"user_id": user_id, "text": text, "buttons": buttons})
            except Exception:
                logger.exception("[Cumpleaños] no se pudo enviar el aviso (%s)", stage)
                report["failed"] += 1
                continue
            # Si el del día sale ya de tarde (la Pi estaba parada), hace también de recordatorio.
            stages = ["day", "again"] if stage == "day" and now.time() >= AGAIN_AT else [stage]
            lg.store.add_person_notices([(e["date_id"], e["occ"].isoformat(), s) for e in part for s in stages])
            report[stage] += len(part)
    return report
