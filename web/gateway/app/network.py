"""Conexión de la Pi: cada minuto mide cuánto tardan en responder internet y el router, y lo guarda.

Con los dos se sabe qué falla en un corte: si tampoco responde el router, es la wifi de la Pi; si el
router responde, es la salida a internet (operadora). Son 5 pings pequeños a cada uno: casi no gasta datos.

Se guarda en un SQLite junto al gateway (fuera de git), KEEP_DAYS días. Una fila por minuto; un minuto sin
fila es que la Pi o la web estaban paradas (se ve como un hueco, no como un corte).
"""

import asyncio
import logging
import re
import sqlite3
import threading
import time
from pathlib import Path
from statistics import median

from . import config

logger = logging.getLogger(__name__)
TICK_S = 60
KEEP_DAYS = 90
PINGS = 5
# Horas que se pueden pedir y minutos de cada punto de la gráfica (unos 300 puntos como mucho).
RANGES = {1: 1, 6: 2, 12: 3, 24: 5, 168: 30, 720: 120}
MAX_CUTS = 50

_RTT = re.compile(r"= [\d.]+/([\d.]+)/")
_LOSS = re.compile(r"([\d.]+)% packet loss")


def parse_ping(output: str) -> tuple[float | None, int]:
    """(milisegundos de media, % perdido) de la salida de `ping -q`. Sin respuesta: (None, 100)."""
    loss = _LOSS.search(output)
    rtt = _RTT.search(output)
    return (round(float(rtt.group(1)), 1) if rtt else None, round(float(loss.group(1))) if loss else 100)


def router_ip(path: str = "/proc/net/route") -> str | None:
    """Puerta de enlace por defecto (en hexadecimal y al revés en /proc)."""
    try:
        for line in Path(path).read_text().splitlines()[1:]:
            f = line.split()
            if len(f) > 3 and f[1] == "00000000" and int(f[3], 16) & 2:
                return ".".join(str(b) for b in reversed(bytes.fromhex(f[2])))
    except (OSError, ValueError):
        pass
    return None


async def _ping(host: str | None) -> tuple[float | None, int]:
    if not host:
        return None, 100
    proc = await asyncio.create_subprocess_exec(
        "ping", "-q", "-n", "-c", str(PINGS), "-i", "0.3", "-W", "2", host,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), 20)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return None, 100
    return parse_ping(out.decode(errors="replace"))


class Store:
    def __init__(self, path: Path):
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        with self._conn:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("CREATE TABLE IF NOT EXISTS samples (at INTEGER PRIMARY KEY, net_ms REAL,"
                               " net_loss INTEGER NOT NULL, router_ms REAL, router_loss INTEGER NOT NULL)")

    def add(self, at: int, net: tuple, router: tuple) -> None:
        with self._lock, self._conn:
            self._conn.execute("INSERT OR REPLACE INTO samples VALUES (?, ?, ?, ?, ?)", (at, *net, *router))
            self._conn.execute("DELETE FROM samples WHERE at < ?", (at - KEEP_DAYS * 86400,))

    def since(self, at: int) -> list[tuple]:
        with self._lock:
            return self._conn.execute("SELECT * FROM samples WHERE at >= ? ORDER BY at", (at,)).fetchall()

    def last_at(self) -> int | None:
        with self._lock:
            return self._conn.execute("SELECT MAX(at) FROM samples").fetchone()[0]

    def close(self) -> None:
        self._conn.close()


def find_cuts(rows: list[tuple]) -> list[dict]:
    """Minutos seguidos sin ninguna respuesta de internet, del más reciente al más antiguo."""
    cuts: list[dict] = []
    last = None
    for at, _, net_loss, _, router_loss in rows:
        if net_loss >= 100:
            wifi = router_loss >= 100
            if last is not None and cuts and cuts[-1]["_last"] == last and at - last <= TICK_S * 2:
                cuts[-1]["_last"] = at
                cuts[-1]["_wifi"] += wifi
                cuts[-1]["_n"] += 1
            else:
                cuts.append({"start": at, "_last": at, "_wifi": int(wifi), "_n": 1})
        last = at
    return [{"start": c["start"], "minutes": round((c["_last"] - c["start"]) / 60) + 1,
             "cause": "wifi" if c["_wifi"] * 2 >= c["_n"] else "internet"} for c in reversed(cuts)]


def history(store: Store, hours: int, now: int | None = None) -> dict:
    """Puntos de la gráfica (mediana de cada tramo), resumen y cortes de las últimas `hours` horas."""
    now = int(time.time()) if now is None else now
    step = RANGES[hours] * 60
    first = (now - hours * 3600) // step * step + step
    rows = store.since(first)
    buckets: dict[int, list[tuple]] = {}
    for r in rows:
        buckets.setdefault(r[0] // step * step, []).append(r)

    def mid(values: list) -> float | None:
        values = [v for v in values if v is not None]
        return round(median(values), 1) if values else None

    points = []
    for at in range(first, now + 1, step):
        b = buckets.get(at, [])
        points.append({"at": at, "net_ms": mid([r[1] for r in b]), "router_ms": mid([r[3] for r in b]),
                       "loss": round(sum(r[2] for r in b) / len(b), 1) if b else None,
                       "cut": sum(r[2] >= 100 for r in b)})
    cuts = find_cuts(rows)
    ok = sum(r[2] < 100 for r in rows)
    return {"hours": hours, "step_minutes": RANGES[hours], "points": points,
            "net_ms": mid([r[1] for r in rows]), "router_ms": mid([r[3] for r in rows]),
            "up_pct": round(100 * ok / len(rows), 2) if rows else None,
            "loss_pct": round(sum(r[2] for r in rows) / len(rows), 1) if rows else None,
            "minutes": len(rows), "cuts": cuts[:MAX_CUTS], "cuts_total": len(cuts)}


async def run(store: Store) -> None:
    while True:
        started = int(time.time())
        try:
            net, router = await asyncio.gather(_ping(config.NETWORK_HOST), _ping(router_ip()))
            await asyncio.to_thread(store.add, started, net, router)
        except Exception:
            logger.exception("[Red] no se pudo medir la conexión")
        # Siempre al empezar el minuto: así cada minuto tiene su medida y la gráfica de 1 h no deja huecos.
        await asyncio.sleep(TICK_S - time.time() % TICK_S + 0.5)
