"""Lógica compartida por la API (app y web) y las tools del bot."""

import calendar
import re
import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

from svc_common import ServiceError

from . import categories, config
from .db import TYPES, Store

store = Store(config.DB_FILE)


def today() -> date:
    return datetime.now(ZoneInfo(config.TIMEZONE)).date()


def require_user(user_id: str) -> None:
    if user_id not in config.USER_IDS:
        raise ServiceError("forbidden", "No tienes acceso a las finanzas", 403)


def month_range(month: str = "") -> tuple[str, str, str]:
    """("2026-12", "2026-12-01", "2026-12-31"); sin mes, el actual."""
    month = month or today().strftime("%Y-%m")
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        raise ServiceError("invalid_arguments", "El mes debe tener formato YYYY-MM", 422)
    y, m = map(int, month.split("-"))
    if not 1 <= m <= 12:
        raise ServiceError("invalid_arguments", "Mes no válido", 422)
    return month, f"{month}-01", f"{month}-{calendar.monthrange(y, m)[1]:02d}"


def validate(t: dict) -> dict:
    """Comprueba y normaliza un movimiento que llega de la app o del bot."""
    if t.get("type") not in TYPES:
        raise ServiceError("invalid_arguments", "type debe ser expense, income o set_aside", 422)
    category = categories.RETIRED.get(t.get("category", ""), t.get("category", ""))
    if categories.KINDS.get(category) != t["type"]:
        raise ServiceError("invalid_arguments", f"Categoría no válida para {t['type']}: {t.get('category')}", 422)
    try:
        date.fromisoformat(t.get("date", ""))
    except ValueError:
        raise ServiceError("invalid_arguments", "date debe tener formato YYYY-MM-DD", 422)
    cents = t.get("cents")
    if not isinstance(cents, int) or isinstance(cents, bool) or not 0 < cents <= 100_000_000:
        raise ServiceError("invalid_arguments", "cents debe ser un entero positivo", 422)
    note = str(t.get("note", ""))[:200].strip()
    tid = str(t.get("id") or uuid.uuid4())
    try:
        uuid.UUID(tid)
    except ValueError:
        raise ServiceError("invalid_arguments", "id debe ser un UUID", 422)
    out = {"id": tid, "date": t["date"], "type": t["type"], "category": category, "cents": cents, "note": note}
    if "debt_id" in t:      # sin la clave, el enlace con la deuda no se toca
        out["debt_id"] = check_uuid(t["debt_id"]) if t["debt_id"] else None
    if "goal_id" in t:      # lo mismo con la bucket list
        out["goal_id"] = check_uuid(t["goal_id"]) if t["goal_id"] else None
    if t.get("split_pending") is not None:      # solo los gastos se reparten
        out["split_pending"] = bool(t["split_pending"]) and t["type"] == "expense"
    return out


def summary(month: str = "") -> dict:
    month, start, end = month_range(month)
    items = store.list(start, end)
    by_cat: dict[str, dict] = {}
    totals = {"expense": 0, "income": 0, "set_aside": 0}
    for t in items:
        totals[t["type"]] += t["cents"]
        row = by_cat.setdefault(t["category"], {
            "category": t["category"], "name": categories.NAMES.get(t["category"], t["category"]),
            "type": t["type"], "cents": 0, "count": 0,
        })
        row["cents"] += t["cents"]
        row["count"] += 1
    return {
        "month": month,
        "income_cents": totals["income"],
        "expense_cents": totals["expense"],
        "set_aside_cents": totals["set_aside"],
        "balance_cents": totals["income"] - totals["expense"] - totals["set_aside"],
        "count": len(items),
        "by_category": sorted(by_cat.values(), key=lambda r: -r["cents"]),
    }


def check_month(month: str) -> str:
    return month_range(month)[0]


def shift_month(month: str, delta: int) -> str:
    y, m = map(int, month.split("-"))
    i = y * 12 + (m - 1) + delta
    return f"{i // 12:04d}-{i % 12 + 1:02d}"


def check_uuid(value: str | None) -> str:
    v = str(value or uuid.uuid4())
    try:
        uuid.UUID(v)
    except ValueError:
        raise ServiceError("invalid_arguments", "id debe ser un UUID", 422)
    return v


def check_cents(value, allow_zero: bool = False) -> int:
    ok = isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 100_000_000
    if not ok or (value == 0 and not allow_zero):
        raise ServiceError("invalid_arguments", "Importe no válido", 422)
    return value
