"""Lo que no es de un dominio: actividad del bot, copias, conexión, reinicios y estado de la Pi."""

import json
import math
import random
import time
from datetime import UTC, datetime, timedelta

from . import meister
from .runtime import FRIEND_ID, SERVICES, USER_ID, load

GB = 1024**3
_started = time.time()

# (texto, respuesta, herramientas)
_CHATS = [
    ("¿Qué tengo para hoy?", "Tienes 5 ToDos para hoy y una reunión a las 10:00.", ["todos__get_todos", "tasks__get_tasks_due"]),
    ("Apunta 12,50 de comida", "Apuntado: 12,50 € en Comer fuera.", ["finances__add_transaction"]),
    ("¿Cuánto llevo gastado este mes?", "Llevas algo más de la mitad del presupuesto.", ["finances__get_month_summary"]),
    ("Recuérdame mañana a las 9 llamar al taller", "Hecho: te aviso mañana a las 9:00.", ["todos__add_reminder"]),
    ("Añade leche a la lista de la compra", "Añadido a la compra.", ["tasks__create_task"]),
    ("¿Cuándo es el cumpleaños de Marta?", "Dentro de unos días. Cumple 29.", ["todos__get_people"]),
    ("Marca como hecho lo del paquete", "Marcado como hecho.", ["todos__update_todo"]),
    ("Gracias", "¡De nada!", []),
]
_ERRORS = [(1.2, "Pásame el resumen de la semana", "tasks: MeisterTask no responde (tiempo agotado)"),
           (6.4, "Apunta la gasolina", "OpenAI: límite de peticiones alcanzado, inténtalo más tarde"),
           (38, "¿Qué hay para cenar?", "OpenAI: error interno del servidor")]


def seed_bot() -> None:
    config = load("bot", "config")
    store = load("bot", "store").InteractionStore(config.DB_FILE)
    rng = random.Random(3)
    now = datetime.now(UTC)
    rows = []
    for ago in range(89, -1, -1):
        for _ in range(rng.choice([0, 1, 2, 3, 3, 4, 5, 7])):
            text, reply, tools = rng.choice(_CHATS)
            ts = now - timedelta(days=ago, minutes=rng.uniform(1, 700))
            kind = rng.choices(["text", "voice", "button"], [70, 22, 8])[0]
            rows.append((ts, rng.choices([USER_ID, FRIEND_ID], [85, 15])[0], kind, text, reply, tools,
                         rng.randint(2800, 9500), rng.randint(40, 320), None))
    for ago, text, error in _ERRORS:
        rows.append((now - timedelta(days=ago), USER_ID, "text", text, None, [], 3100, 0, error))
    rows.sort(key=lambda r: r[0])
    with store._lock, store._conn:
        store._conn.executemany(
            "INSERT INTO interactions (ts, user_id, kind, text, reply, tool_calls, prompt_tokens, completion_tokens, error)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(ts.isoformat(timespec="seconds"), user, kind, text, reply,
              json.dumps([{"name": t, "args": {}} for t in tools]), p, c, error)
             for ts, user, kind, text, reply, tools, p, c, error in rows])


def seed_tasks() -> None:
    load("services/tasks", "config").USERS_FILE.write_text(json.dumps(meister.USERS, ensure_ascii=False))


def seed_backups() -> None:
    """Copias ya hechas (ficheros vacíos del tamaño justo) y una imagen de la SD guardada."""
    backup, config, service = (load("services/backups", m) for m in ("backup", "config", "service"))
    now = backup.now_local()
    last = now.replace(hour=3, minute=30, second=4, microsecond=0)
    if last > now:
        last -= timedelta(days=1)
    messages = []
    for ago in [*range(7), 13, 20, 27, 45, 75, 106, 137, 167, 198]:
        at = last - timedelta(days=ago)
        path = config.BACKUPS_DIR / f"vbh-backup-{at:%Y-%m-%d_%H%M}.tar.gz.age"
        with path.open("wb") as f:
            f.truncate(412_000 - ago * 900)
        messages.append({"message_id": 900 - ago, "date": at.date().isoformat(), "file": path.name, "at": at.isoformat(),
                         "deleted": ago > 0 and not service.keeper(at.date())})
    fin, todos = load("services/finances", "finance").store, load("services/todos", "logic").store
    counts = {"movimientos": fin.count(), "todos_pendientes": len(todos.todos()), "todos_total": len(todos.todos(everything=True)),
              "avisos": len(todos.reminders(False)), "mensajes_bot": 300}
    service.save({
        "settings": {"time": "03:30", "channel": True}, "last_ok_at": last.isoformat(), "last_daily_date": last.date().isoformat(),
        "last": {"ok": True, "at": last.isoformat(), "reason": "daily", "bytes": 412_000, "counts": counts,
                 "file": messages[0]["file"], "channel": {"ok": True, "message_id": 900}},
        "channel_messages": messages[::-1]})
    at = now - timedelta(days=23)
    image = {"file": f"vbh-sd-{at:%Y-%m-%d_%H%M}.img.zst.age", "at": at.isoformat(timespec="seconds"), "ts": at.timestamp(),
             "raw_bytes": 9_400_000_000, "bytes": 2_600_000_000, "sha256": "0" * 64,
             "saved_at": (at + timedelta(hours=1)).isoformat(timespec="seconds")}
    (config.SDIMAGE_DIR / "saved.json").write_text(json.dumps(image))


# --- Conexión y reinicios de la Pi --------------------------------------------------------------

_DAY = 86400
# (hace cuántos segundos se fue, cuánto estuvo apagada, de golpe)
_REBOOTS = [(12 * _DAY + 4000, 240, False), (24 * _DAY + 9000, 7800, True), (71 * _DAY, 1500, True)]
# (hace cuántos minutos, cuántos duró, culpa de la wifi)
_CUTS = [(38, 3, False), (410, 6, True), (1150, 2, False), (4300, 18, False), (9100, 5, True), (21000, 44, False), (33000, 4, True)]


def sample(at: int, rng: random.Random) -> tuple:
    """Una medida creíble: por la noche va algo más lenta."""
    hour = datetime.fromtimestamp(at).hour + (at % 3600) / 3600
    base = 17 + 7 * max(0.0, math.sin((hour - 14) / 24 * 2 * math.pi))
    spike = rng.uniform(20, 90) if rng.random() < .012 else 0
    return (at, round(base + abs(rng.gauss(0, 2.2)) + spike, 1), 20 if rng.random() < .008 else 0,
            round(3.2 + abs(rng.gauss(0, .9)), 1), 0)


def seed_web() -> None:
    boots, config, network = (load("web/gateway", m) for m in ("boots", "config", "network"))
    now = int(_started)
    events = [{"boot_id": f"demo-{i}", "sudden": sudden, "off": now - ago, "on": now - ago + lasted, "done": True}
              for i, (ago, lasted, sudden) in enumerate(_REBOOTS)]
    boots._write({"boot_id": boots.boot_id(), "clean_stop": None, "since": now - 190 * _DAY, "events": events})

    rng = random.Random(5)
    minute = now // 60 * 60
    cuts = {ago + n: wifi for ago, lasted, wifi in _CUTS for n in range(lasted)}
    rows = []
    for ago in range(30 * 1440, 0, -1):
        at = minute - ago * 60
        if any(e["off"] <= at <= e["on"] for e in events):
            continue                                    # apagada: no hay medida
        row = sample(at, rng)
        if ago in cuts:
            row = (at, None, 100, None, 100) if cuts[ago] else (at, None, 100, row[3], 0)
        rows.append(row)
    store = network.Store(config.NETWORK_DB)
    with store._conn:
        store._conn.executemany("INSERT OR REPLACE INTO samples VALUES (?, ?, ?, ?, ?)", rows)
    store.close()
    # Todas las secciones a la vista, también Gastos en el menú.
    config.APPEARANCE_FILE.write_text(json.dumps({"layout": {"mode": "auto", "hidden_menu": []}}))


def pi_snapshot() -> dict:
    """El estado de una Pi inventada: nunca el del equipo donde corre la demostración."""
    now = time.time()
    wave = math.sin(now / 90)
    used = round(905 + 24 * wave)
    return {"temperature_c": round(49.5 + 1.8 * wave, 1),
            "memory_mb": {"total": 1845, "available": 1845 - used, "used": used, "swap_total": 512, "swap_used": 38},
            "load_avg": [round(.34 + .12 * wave, 2), .31, .28],
            "uptime_s": int(now - _started + _REBOOTS[0][0] - _REBOOTS[0][1]),
            "disk_gb": {"total": 58.2, "used": 14.6, "free": 41.1}}


def health(name: str) -> dict:
    return {"service": name, "version": "0.1.0", "status": "ok", "rss_mb": SERVICES[name],
            "uptime_s": int(time.time() - _started + 3 * _DAY + 5200)}
