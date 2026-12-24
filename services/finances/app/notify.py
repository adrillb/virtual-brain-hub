"""Avisos de finanzas por Telegram: alertas de presupuesto y recordatorio de apuntar.

- Alertas: tras guardar movimientos se mira el mes de cada uno; cada umbral (de cada categoría con
  presupuesto y del total) avisa una sola vez por mes. Lo ya avisado se guarda en meta "alerts_sent".
- Por repartir: una vez a la semana, los gastos marcados a los que aún les falta la cifra final.
- Recordatorio: un hilo mira cada minuto; a la hora elegida, si el último movimiento apuntado tiene más
  de N días, avisa (una vez al día como mucho).
"""

import json
import logging
import threading
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from svc_common import INTERNAL_TOKEN_HEADER

from . import config
from . import categories
from . import finance as fin
from . import planning
from . import settings as st

logger = logging.getLogger(__name__)
TICK_S = 60


def _eur(cents: int) -> str:
    return f"{round(cents / 100):,} €".replace(",", ".")


def _post(text: str) -> None:
    for user_id in sorted(config.USER_IDS):
        httpx.post(f"{config.BOT_URL}/notify", json={"user_id": user_id, "text": text},
                      headers={INTERNAL_TOKEN_HEADER: config.INTERNAL_TOKEN}, timeout=10).raise_for_status()


def pending_alerts(month: str) -> list[tuple[str, str]]:
    """(clave, texto) de los umbrales alcanzados este mes que aún no se han avisado."""
    cfg = st.get()["budget_alerts"]
    if not cfg["enabled"]:
        return []
    sent = set(json.loads(fin.store.get_meta("alerts_sent") or "{}").get(month, []))
    d = planning.dashboard(month, 3)
    checks = []
    if cfg["categories"]:
        checks += [(c["category"], c["name"], c["spent"], c["budget"]) for c in d["by_category"] if c["budget"]]
    if cfg["total"] and d["budget_total"]:
        checks.append(("total", "", d["current"]["expense"], d["budget_total"]))
    out = []
    for key, name, spent, budget in checks:
        reached = [t for t in cfg["thresholds"] if spent * 100 >= budget * t]
        if not reached:
            continue
        top = max(reached)                      # si se salta varios de golpe, un solo aviso con el mayor
        if f"{key}:{top}" in sent:
            continue
        icon = "🚨" if top >= 100 else "⚠️"
        what = f"de {name}" if name else "del presupuesto total"
        pct = round(100 * spent / budget)
        text = (f"{icon} Te has pasado {what}: {_eur(spent)} de {_eur(budget)} ({pct} %)" if spent > budget
                else f"{icon} Llevas el {pct} % {what}: {_eur(spent)} de {_eur(budget)}")
        out.append((f"{key}:{top}", text, [f"{key}:{t}" for t in reached]))
    return out


def check_alerts(months: set[str], send=None) -> list[str]:
    """Envía las alertas pendientes de esos meses (solo el actual: no se avisa de meses pasados)."""
    current = fin.today().strftime("%Y-%m")
    if current not in months:
        return []
    send = send or _post
    texts: list[str] = []
    alerts = pending_alerts(current)
    if not alerts:
        return []
    sent_all = json.loads(fin.store.get_meta("alerts_sent") or "{}")
    sent = set(sent_all.get(current, []))
    for _key, text, keys in alerts:
        try:
            send(text)
        except Exception:
            logger.exception("[Finanzas] no se pudo enviar una alerta de presupuesto")
            continue
        sent.update(keys)                       # los umbrales menores también quedan avisados
        texts.append(text)
    # Solo se guarda el mes actual (y el anterior), para que no crezca.
    prev = fin.shift_month(current, -1)
    fin.store.set_meta("alerts_sent", json.dumps({m: v for m, v in {**sent_all, current: sorted(sent)}.items()
                                                  if m in (current, prev)}))
    return texts


def baseline() -> int:
    """La primera vez (sin nada guardado): da por avisado lo ya alcanzado este mes, sin enviarlo,
    para que al estrenar las alertas no lleguen de golpe las de un mes ya pasado de presupuesto."""
    if fin.store.get_meta("alerts_sent") is not None:
        return 0
    month = fin.today().strftime("%Y-%m")
    keys = sorted({k for _, _, ks in pending_alerts(month) for k in ks})
    fin.store.set_meta("alerts_sent", json.dumps({month: keys}))
    return len(keys)


def check_alerts_async(items: list[dict]) -> None:
    """Tras guardar movimientos: en segundo plano, para no retrasar la respuesta."""
    if not config.BOT_URL:
        return
    months = {t["date"][:7] for t in items if t.get("type") == "expense"}
    if months:
        threading.Thread(target=lambda: _safe(check_alerts, months), daemon=True).start()


def _safe(fn, *args):
    try:
        return fn(*args)
    except Exception:
        logger.exception("[Finanzas] fallo comprobando alertas")


def reminder_text(now: datetime) -> str | None:
    """Texto del recordatorio si toca ahora (hora local naive), o None."""
    cfg = st.get()["log_reminder"]
    if not cfg["enabled"] or now.strftime("%H:%M") < cfg["time"]:
        return None
    today = now.strftime("%Y-%m-%d")
    if fin.store.get_meta("log_reminder_sent") == today:
        return None
    last = fin.store.last_created_at()
    if last:
        last_local = datetime.fromisoformat(last).astimezone(ZoneInfo(config.TIMEZONE)).replace(tzinfo=None)
        days = (now - last_local).days
        if days < cfg["days"]:
            return None
        return f"✍️ Llevas {days} días sin apuntar ningún gasto. ¿Te queda alguno por apuntar?"
    return "✍️ Aún no has apuntado ningún gasto. ¿Empezamos?"


def tick(now: datetime | None = None, send=None) -> bool:
    now = now or datetime.now(ZoneInfo(config.TIMEZONE)).replace(tzinfo=None, second=0, microsecond=0)
    text = reminder_text(now)
    if not text:
        return False
    (send or _post)(text)
    fin.store.set_meta("log_reminder_sent", now.strftime("%Y-%m-%d"))
    return True


def split_text(limit: int = 10) -> str | None:
    """Los gastos por repartir (los más antiguos primero, que son los que más se olvidan)."""
    items = [t for t in fin.store.list() if t["split_pending"]][::-1]
    if not items:
        return None
    lines = ["⚖️ Tienes 1 gasto por repartir:" if len(items) == 1 else f"⚖️ Tienes {len(items)} gastos por repartir:"]
    for t in items[:limit]:
        what = t["note"] or categories.NAMES.get(t["category"], t["category"])
        amount = f"{t['cents'] / 100:,.2f} €".translate(str.maketrans(",.", ".,"))
        lines.append(f"  • {what}: {amount} ({int(t['date'][8:])}/{int(t['date'][5:7])})")
    if len(items) > limit:
        lines.append(f"  … y {len(items) - limit} más")
    return "\n".join([*lines, "Cuando sepas la cifra final, cámbiala en la app de gastos."])


def split_tick(now: datetime | None = None, send=None) -> bool:
    """El aviso semanal. Cada cita se da por pasada aunque no haya nada que avisar, para que marcar un gasto
    a mitad de semana no lo dispare; si la Pi estaba apagada a esa hora, se envía al volver."""
    now = now or datetime.now(ZoneInfo(config.TIMEZONE)).replace(tzinfo=None, second=0, microsecond=0)
    cfg = st.get()["split_reminder"]
    hour, minute = map(int, cfg["time"].split(":"))
    slot = (now - timedelta(days=(now.weekday() - cfg["weekday"]) % 7)).replace(hour=hour, minute=minute, second=0,
                                                                                 microsecond=0)
    if slot > now:
        slot -= timedelta(days=7)
    key = slot.strftime("%Y-%m-%dT%H:%M")
    seen = fin.store.get_meta("split_reminder_slot")
    if seen is not None and seen >= key:
        return False
    # La primera vez no hay cita anterior con la que comparar: empieza a contar desde aquí.
    text = split_text() if cfg["enabled"] and seen is not None else None
    if text:
        (send or _post)(text)
    fin.store.set_meta("split_reminder_slot", key)
    return bool(text)


class Scheduler:
    def __init__(self):
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="finances-notify", daemon=True)

    def start(self) -> None:
        self._thread.start()
        cfg = st.get()["log_reminder"]
        logger.info("[Finanzas] avisos en marcha (recordatorio de apuntar: %s)",
                    f"{cfg['days']} días, a las {cfg['time']}" if cfg["enabled"] else "desactivado")

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                if tick():
                    logger.info("[Finanzas] recordatorio de apuntar enviado")
            except Exception:
                logger.exception("[Finanzas] fallo en el recordatorio de apuntar")
            try:
                if split_tick():
                    logger.info("[Finanzas] aviso de gastos por repartir enviado")
            except Exception:
                logger.exception("[Finanzas] fallo en el aviso de gastos por repartir")
            self._stop.wait(TICK_S)

