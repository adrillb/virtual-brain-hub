"""Plan (presupuestos, gastos fijos, objetivos de apartado), deudas, bucket list y dashboard."""

from collections import defaultdict
from datetime import date

from svc_common import ServiceError

from . import categories
from . import finance as fin

store = fin.store

PLAN_KINDS = ("budget", "fixed", "target")


# --- Plan ----------------------------------------------------------------------------------


def _value_at(rows: list[dict], month: str) -> int:
    """Último valor vigente en `month` (filas ordenadas por valid_from)."""
    value = 0
    for r in rows:
        if r["valid_from"] <= month:
            value = r["cents"]
    return value


def _grouped(kind: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = defaultdict(list)
    for r in store.plan_rows(kind):
        out[r["key"]].append(r)
    return out


def plan_at(month: str) -> dict:
    """Presupuestos, fijos y objetivos vigentes en un mes.

    El presupuesto de Casa es la suma de los gastos fijos si hay alguno; si no, el suyo propio.
    """
    budgets = {k: _value_at(rows, month) for k, rows in _grouped("budget").items()}
    fixed = {k: _value_at(rows, month) for k, rows in _grouped("fixed").items()}
    fixed = {k: v for k, v in fixed.items() if v > 0}
    if fixed:
        budgets["house"] = sum(fixed.values())
    budgets = {k: v for k, v in budgets.items() if v > 0}
    targets = {k: _value_at(_grouped("target").get(k, []), month) for k in categories.TARGETS}
    return {"budgets": budgets, "fixed": fixed, "targets": targets}


def get_plan() -> dict:
    month = fin.today().strftime("%Y-%m")
    current = plan_at(month)
    return {
        "month": month,
        **current,
        "fixed_list": [{"name": k, "cents": v} for k, v in sorted(current["fixed"].items(), key=lambda kv: -kv[1])],
    }


def set_plan(kind: str, key: str, cents: int, valid_from: str = "") -> dict:
    """Cambia un valor desde un mes (por defecto el actual). Los meses anteriores no cambian."""
    if kind not in PLAN_KINDS:
        raise ServiceError("invalid_arguments", "kind debe ser budget, fixed o target", 422)
    key = key.strip()
    if kind == "budget" and categories.KINDS.get(key) != "expense":
        raise ServiceError("invalid_arguments", f"Categoría de gasto desconocida: {key}", 422)
    if kind == "target" and key not in categories.TARGETS:
        raise ServiceError("invalid_arguments", "El objetivo debe ser savings o investment", 422)
    if kind == "fixed" and not 0 < len(key) <= 60:
        raise ServiceError("invalid_arguments", "El gasto fijo necesita un nombre", 422)
    valid_from = fin.check_month(valid_from or fin.today().strftime("%Y-%m"))
    store.set_plan(kind, key, fin.check_cents(cents, allow_zero=True), valid_from)
    return get_plan()


# --- Deudas y bucket list --------------------------------------------------------------------


def get_debts() -> list[dict]:
    debts = store.debts()
    for d in debts:
        paid = sum(p["cents"] for p in d["payments"])
        d["paid_cents"] = paid
        d["remaining_cents"] = max(d["initial_cents"] - paid, 0)
        d["progress"] = round(min(paid / d["initial_cents"], 1), 4)
    return debts


def save_debt(d: dict) -> list[dict]:
    creditor = str(d.get("creditor", "")).strip()[:60]
    if not creditor:
        raise ServiceError("invalid_arguments", "Falta el acreedor", 422)
    store.upsert_debt({"id": fin.check_uuid(d.get("id")), "creditor": creditor,
                       "initial_cents": fin.check_cents(d.get("initial_cents")),
                       "note": str(d.get("note", ""))[:200].strip()})
    return get_debts()


def save_payment(p: dict) -> list[dict]:
    debt_id = fin.check_uuid(p.get("debt_id"))
    if not store.debt_exists(debt_id):
        raise ServiceError("not_found", "Esa deuda no existe", 404)
    try:
        date.fromisoformat(p.get("date", ""))
    except (TypeError, ValueError):
        raise ServiceError("invalid_arguments", "date debe tener formato YYYY-MM-DD", 422)
    store.upsert_payment({"id": fin.check_uuid(p.get("id")), "debt_id": debt_id, "date": p["date"],
                          "cents": fin.check_cents(p.get("cents")), "note": str(p.get("note", ""))[:200].strip()})
    return get_debts()


def save_goal(g: dict) -> list[dict]:
    name = str(g.get("name", "")).strip()[:80]
    if not name:
        raise ServiceError("invalid_arguments", "Falta el nombre", 422)
    store.upsert_goal({"id": fin.check_uuid(g.get("id")), "name": name,
                       "price_cents": fin.check_cents(g.get("price_cents", 0), allow_zero=True),
                       "saved_cents": fin.check_cents(g.get("saved_cents", 0), allow_zero=True),
                       "done": bool(g.get("done"))})
    return store.goals()


# --- Dashboard ---------------------------------------------------------------------------------


def dashboard(month: str = "", months: int = 12) -> dict:
    month = fin.check_month(month or fin.today().strftime("%Y-%m"))
    months = max(3, min(months, 60))
    first = fin.shift_month(month, -(months - 1))
    _, _, last_day = fin.month_range(month)

    # Por mes y tipo/categoría (todo el histórico hasta el mes elegido, para el patrimonio).
    per_month: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for t in store.list(date_to=last_day):
        m = t["date"][:7]
        per_month[m][t["type"]] += t["cents"]
        per_month[m][t["category"]] += t["cents"]

    def totals(m: str) -> dict:
        row = per_month.get(m, {})
        income, expense = row.get("income", 0), row.get("expense", 0)
        savings, investment = row.get("to_savings", 0), row.get("to_investment", 0)
        return {"month": m, "income": income, "expense": expense, "savings": savings,
                "investment": investment, "free": income - expense - savings - investment}

    series = [totals(fin.shift_month(first, i)) for i in range(months)]

    # Patrimonio: acumulado de lo apartado (inversión con histórico; ahorro desde que se apunta).
    acc = {"savings": 0, "investment": 0}
    wealth = []
    for m in sorted(per_month):
        acc["savings"] += per_month[m].get("to_savings", 0)
        acc["investment"] += per_month[m].get("to_investment", 0)
        if m >= first:
            wealth.append({"month": m, **acc})

    # Mes elegido: presupuesto por categoría y media de los 6 meses anteriores con gasto.
    plan = plan_at(month)
    prev = [fin.shift_month(month, -i) for i in range(1, 7)]
    prev_with_data = [m for m in prev if per_month.get(m, {}).get("expense")]
    row = per_month.get(month, {})
    by_category = []
    for cid, _, _ in categories.EXPENSE:
        name = categories.NAMES[cid]
        spent = row.get(cid, 0)
        avg = round(sum(per_month[m].get(cid, 0) for m in prev_with_data) / len(prev_with_data)) if prev_with_data else 0
        budget = plan["budgets"].get(cid, 0)
        if spent or budget or avg:
            by_category.append({"category": cid, "name": name, "spent": spent, "budget": budget, "avg_6m": avg})
    by_category.sort(key=lambda r: -max(r["spent"], r["budget"]))

    current = totals(month)
    today = fin.today()
    y, mm = map(int, month.split("-"))
    days_in_month = int(last_day[-2:])
    if (today.year, today.month) == (y, mm):
        day = today.day
    elif (today.year, today.month) > (y, mm):
        day = days_in_month
    else:
        day = 0

    return {
        "month": month,
        "day": day,
        "days_in_month": days_in_month,
        "current": current,
        "budget_total": sum(plan["budgets"].values()),
        "targets": {
            "savings": {"target": plan["targets"]["savings"], "actual": current["savings"]},
            "investment": {"target": plan["targets"]["investment"], "actual": current["investment"]},
        },
        "by_category": by_category,
        "series": series,
        "wealth": wealth,
        "wealth_total": acc,
        "debts": [{k: d[k] for k in ("id", "creditor", "initial_cents", "paid_cents", "remaining_cents", "progress")}
                  for d in get_debts()],
        "categories": [{"id": c, "name": categories.NAMES[c]} for c, _, _ in categories.EXPENSE],
    }


# --- Histórico con filtros ---------------------------------------------------------------------

TYPE_SERIES = ("income", "expense", "investment", "savings")


def history(month_from: str = "", month_to: str = "", categories_filter: list[str] | None = None,
            group: str = "type") -> dict:
    """Totales por mes entre dos meses (incluidos).

    group = "type": una serie por tipo (ingresos, gastos, inversión, ahorro); si hay categorías,
    solo cuentan los movimientos de esas categorías. group = "category": una serie por categoría.
    """
    if group not in ("type", "category"):
        raise ServiceError("invalid_arguments", "group debe ser type o category", 422)
    cats = [c for c in (categories_filter or []) if c]
    unknown = [c for c in cats if c not in categories.KINDS]
    if unknown:
        raise ServiceError("invalid_arguments", f"Categorías desconocidas: {', '.join(unknown)}", 422)
    if group == "category" and not cats:
        raise ServiceError("invalid_arguments", "Elige al menos una categoría", 422)

    oldest = store.list(limit=None)
    first_month = min((t["date"][:7] for t in oldest), default=fin.today().strftime("%Y-%m"))
    month_to = fin.check_month(month_to or fin.today().strftime("%Y-%m"))
    month_from = fin.check_month(month_from or first_month)
    if month_from > month_to:
        month_from, month_to = month_to, month_from
    months = []
    m = month_from
    while m <= month_to and len(months) < 240:
        months.append(m)
        m = fin.shift_month(m, 1)

    keys = cats if group == "category" else list(TYPE_SERIES)
    index = {m: i for i, m in enumerate(months)}
    series = {k: [0] * len(months) for k in keys}
    _, _, last_day = fin.month_range(month_to)
    # Lo acumulado antes del rango, para poder dibujar el patrimonio desde cualquier mes.
    before = {k: 0 for k in keys}
    for t in store.list(date_to=last_day):
        if cats and t["category"] not in cats:
            continue
        i = index.get(t["date"][:7])
        if i is None:
            if t["date"][:7] < month_from:
                key = t["category"] if group == "category" else \
                    {"to_investment": "investment", "to_savings": "savings"}.get(t["category"], t["type"])
                before[key] += t["cents"]
            continue
        if group == "category":
            series[t["category"]][i] += t["cents"]
        else:
            key = {"to_investment": "investment", "to_savings": "savings"}.get(t["category"], t["type"])
            series[key][i] += t["cents"]

    return {
        "months": months,
        "first_month": first_month,
        "group": group,
        "series": [{"key": k, "name": categories.NAMES.get(k, k), "type": categories.KINDS.get(k, k),
                    "cents": v, "total": sum(v), "before": before[k]} for k, v in series.items()],
    }


_MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
           "noviembre", "diciembre"]


def _eur(cents: int) -> str:
    return f"{round(cents / 100):,} €".replace(",", ".")


def digest() -> dict:
    """Bloque de Finanzas para el resumen diario: gastado en el mes frente al presupuesto y lo que se pasa."""
    d = dashboard("", 3)
    spent, budget = d["current"]["expense"], d["budget_total"]
    month = _MONTHS[int(d["month"][5:]) - 1]
    lines = [f"💶 Finanzas · {month} (día {d['day']} de {d['days_in_month']})"]
    if budget:
        lines.append(f"  Gastado {_eur(spent)} de {_eur(budget)} ({round(100 * spent / budget)} %)")
    else:
        lines.append(f"  Gastado {_eur(spent)} (sin presupuesto)")
    over = [c for c in d["by_category"] if c["budget"] and c["spent"] > c["budget"]]
    if over:
        lines.append("  ⚠️ Se pasan: " + ", ".join(
            f"{c['name']} ({_eur(c['spent'])} de {_eur(c['budget'])})" for c in over))
    return {"text": "\n".join(lines), "spent": spent, "budget": budget, "over": [c["category"] for c in over]}
