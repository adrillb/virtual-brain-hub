"""Avisos de finanzas por Telegram: alertas de presupuesto y recordatorio de apuntar.

- Alertas: tras guardar movimientos se mira el mes de cada uno; cada umbral (de cada categoría con
  presupuesto y del total) avisa una sola vez por mes. Lo ya avisado se guarda en meta "alerts_sent".
- Recordatorio: un hilo mira cada minuto; a la hora elegida, si el último movimiento apuntado tiene más
  de N días, avisa (una vez al día como mucho).
"""

import json
import logging
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from svc_common import INTERNAL_TOKEN_HEADER

from . import config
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
            self._stop.wait(TICK_S)

