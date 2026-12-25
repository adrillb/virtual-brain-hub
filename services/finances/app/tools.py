"""Tools del bot para las finanzas y contexto para su prompt."""

from typing import Any

from svc_common import ServiceError, Tool, ToolRegistry

from . import categories, config, notify
from . import finance as fin

registry = ToolRegistry()

_EXPENSE_NAMES = [name for _, name, _ in categories.EXPENSE]
_INCOME_NAMES = [name for _, name, _ in categories.INCOME]
_SET_ASIDE_NAMES = [name for _, name, _ in categories.SET_ASIDE]


def _euros(cents: int) -> str:
    return f"{cents / 100:.2f} €".replace(".", ",")


@registry.tool(
    name="get_month_summary",
    description="Resumen de finanzas de un mes: ingresos, gastos, apartado (ahorro e inversión), lo que sobra, "
                "total por categoría y presupuesto. Úsalo para '¿cuánto llevo gastado este mes?', "
                "'¿voy bien con el presupuesto?' o '¿cuánto gasté en comida en noviembre?'.",
    parameters={
        "type": "object",
        "properties": {"month": {"type": "string", "description": "Mes en formato YYYY-MM. Vacío = mes actual."}},
    },
)
def get_month_summary(user_id: str, month: str = "") -> dict:
    from . import planning

    s = fin.summary(month)
    plan = planning.plan_at(s["month"])
    return {
        **s,
        "income": _euros(s["income_cents"]),
        "expense": _euros(s["expense_cents"]),
        "set_aside": _euros(s["set_aside_cents"]),
        "free_after_set_aside": _euros(s["balance_cents"]),
        "budget_total": _euros(sum(plan["budgets"].values())),
        "set_aside_targets": {k: _euros(v) for k, v in plan["targets"].items()},
        "by_category": [{**r, "amount": _euros(r["cents"]),
                         "budget": _euros(plan["budgets"][r["category"]]) if r["category"] in plan["budgets"] else None}
                        for r in s["by_category"]],
    }


@registry.tool(
    name="list_transactions",
    description="Lista movimientos (gastos e ingresos) entre dos fechas, opcionalmente de una categoría. "
                "Máximo 100, los más recientes primero.",
    parameters={
        "type": "object",
        "properties": {
            "date_from": {"type": "string", "description": "Fecha inicial YYYY-MM-DD (incluida)"},
            "date_to": {"type": "string", "description": "Fecha final YYYY-MM-DD (incluida)"},
            "category": {"type": "string", "description": "Categoría (opcional)",
                         "enum": [""] + _EXPENSE_NAMES + _INCOME_NAMES + _SET_ASIDE_NAMES},
        },
        "required": ["date_from", "date_to"],
    },
)
def list_transactions(user_id: str, date_from: str, date_to: str, category: str = "") -> dict:
    cat = categories.resolve(category) if category else None
    if category and not cat:
        raise ServiceError("invalid_arguments", f"Categoría desconocida: {category}", 422)
    items = fin.store.list(date_from, date_to, cat, limit=100)
    return {"transactions": [
        {"date": t["date"], "type": t["type"], "category": categories.NAMES.get(t["category"], t["category"]),
         "amount": _euros(t["cents"]), "note": t["note"], "split_pending": t["split_pending"]}
        for t in items
    ]}


@registry.tool(
    name="add_transaction",
    description="Apunta un gasto, un ingreso o un apartado (dinero que se manda a Ahorro o Inversión). "
                "El importe es positivo, en euros. Sin fecha, se apunta hoy. Elige la categoría que mejor encaje.",
    parameters={
        "type": "object",
        "properties": {
            "type": {"type": "string", "enum": ["expense", "income", "set_aside"],
                     "description": "expense = gasto, income = ingreso, set_aside = apartar a ahorro o inversión"},
            "category": {"type": "string", "enum": _EXPENSE_NAMES + _INCOME_NAMES + _SET_ASIDE_NAMES,
                         "description": "Categoría acorde al tipo (Ahorro o Inversión si es set_aside)"},
            "amount": {"type": "number", "description": "Importe en euros, positivo (p. ej. 12.5)"},
            "note": {"type": "string", "description": "Nota breve: qué es o dónde (opcional)"},
            "date": {"type": "string", "description": "Fecha YYYY-MM-DD (opcional, por defecto hoy)"},
            "split_pending": {"type": "boolean", "description": "true solo si el usuario dice que el gasto es a repartir "
                              "y que aún falta la cifra final: queda marcado para que no se le olvide actualizarla."},
        },
        "required": ["type", "category", "amount"],
    },
    access="write",
)
def add_transaction(user_id: str, type: str, category: str, amount: float, note: str = "", date: str = "",
                    split_pending: bool = False) -> dict:
    cat = categories.resolve(category, type)
    if not cat:
        raise ServiceError("invalid_arguments", f"La categoría {category} no es de tipo {type}", 422)
    t = fin.validate({
        "type": type, "category": cat, "cents": round(float(amount) * 100), "note": note,
        "date": date or fin.today().isoformat(), "split_pending": split_pending,
    })
    fin.store.upsert([t], source="telegram")
    notify.check_alerts_async([t])
    return {"saved": True, "date": t["date"], "category": categories.NAMES[cat], "amount": _euros(t["cents"]),
            "type": type, "note": t["note"], "split_pending": t["split_pending"]}


# --- Permisos: las finanzas son personales --------------------------------------------------


def authorize(user_id: str, tool: Tool, args: dict[str, Any]) -> None:
    fin.require_user(user_id)


def visible(user_id: str, tool: Tool) -> bool:
    return user_id in config.USER_IDS


def _names(group) -> str:
    """Nombres de las herramientas; si en Ajustes le puso otro nombre, entre paréntesis."""
    return ", ".join(name + (f" (la llama {categories.NAMES[cid]})" if categories.NAMES[cid] != name else "")
                     for cid, name, _ in group)


def prompt_context(user_id: str) -> str:
    if user_id not in config.USER_IDS:
        return ""
    return (
        "Llevas las finanzas personales del usuario, en euros. "
        f"Categorías de gasto: {_names(categories.EXPENSE)}. Categorías de ingreso: {_names(categories.INCOME)}. "
        "Además existe el apartado (set_aside): dinero que manda a Ahorro o a Inversión; no es un gasto, "
        "pero resta de lo que le sobra en el mes. "
        "Cuando el usuario cuente que ha gastado o cobrado algo, apúntalo con add_transaction y confirma "
        "importe, categoría y fecha en una frase. Horus es su perro. "
        "Gasolina, GLP y demás repostajes van en Combustible; Vehículos es para el resto del coche (taller, seguro, ITV...). "
        "La higiene y el cuidado personal van en Salud. "
        "Para consultas usa get_month_summary o list_transactions."
    )
