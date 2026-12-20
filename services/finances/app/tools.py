"""Tools del bot para las finanzas y contexto para su prompt."""

from typing import Any

from svc_common import ServiceError, Tool, ToolRegistry

from . import categories, config
from . import finance as fin

registry = ToolRegistry()

_EXPENSE_NAMES = [name for _, name, _ in categories.EXPENSE]
_INCOME_NAMES = [name for _, name, _ in categories.INCOME]


def _euros(cents: int) -> str:
    return f"{cents / 100:.2f} €".replace(".", ",")


@registry.tool(
    name="get_month_summary",
    description="Resumen de finanzas de un mes: ingresos, gastos, balance y total por categoría. "
                "Úsalo para preguntas como '¿cuánto llevo gastado este mes?' o '¿cuánto gasté en comida en noviembre?'.",
    parameters={
        "type": "object",
        "properties": {"month": {"type": "string", "description": "Mes en formato YYYY-MM. Vacío = mes actual."}},
    },
)
def get_month_summary(user_id: str, month: str = "") -> dict:
    s = fin.summary(month)
    return {
        **s,
        "income": _euros(s["income_cents"]),
        "expense": _euros(s["expense_cents"]),
        "balance": _euros(s["balance_cents"]),
        "by_category": [{**r, "amount": _euros(r["cents"])} for r in s["by_category"]],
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
                         "enum": [""] + _EXPENSE_NAMES + _INCOME_NAMES},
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
         "amount": _euros(t["cents"]), "note": t["note"]}
        for t in items
    ]}


@registry.tool(
    name="add_transaction",
    description="Apunta un gasto o un ingreso. El importe es positivo, en euros. "
                "Sin fecha, se apunta hoy. Elige la categoría que mejor encaje.",
    parameters={
        "type": "object",
        "properties": {
            "type": {"type": "string", "enum": ["expense", "income"], "description": "expense = gasto, income = ingreso"},
            "category": {"type": "string", "enum": _EXPENSE_NAMES + _INCOME_NAMES,
                         "description": "Categoría (de gasto o de ingreso según el tipo)"},
            "amount": {"type": "number", "description": "Importe en euros, positivo (p. ej. 12.5)"},
            "note": {"type": "string", "description": "Nota breve: qué es o dónde (opcional)"},
            "date": {"type": "string", "description": "Fecha YYYY-MM-DD (opcional, por defecto hoy)"},
        },
        "required": ["type", "category", "amount"],
    },
    access="write",
)
def add_transaction(user_id: str, type: str, category: str, amount: float, note: str = "", date: str = "") -> dict:
    cat = categories.resolve(category, type)
    if not cat:
        raise ServiceError("invalid_arguments", f"La categoría {category} no es de tipo {type}", 422)
    t = fin.validate({
        "type": type, "category": cat, "cents": round(float(amount) * 100), "note": note,
        "date": date or fin.today().isoformat(),
    })
    fin.store.upsert([t], source="telegram")
    return {"saved": True, "date": t["date"], "category": categories.NAMES[cat], "amount": _euros(t["cents"]),
            "type": type, "note": t["note"]}


# --- Permisos: las finanzas son personales --------------------------------------------------


def authorize(user_id: str, tool: Tool, args: dict[str, Any]) -> None:
    fin.require_user(user_id)


def visible(user_id: str, tool: Tool) -> bool:
    return user_id in config.USER_IDS


def prompt_context(user_id: str) -> str:
    if user_id not in config.USER_IDS:
        return ""
    return (
        "Llevas las finanzas personales del usuario, en euros. "
        f"Categorías de gasto: {', '.join(_EXPENSE_NAMES)}. Categorías de ingreso: {', '.join(_INCOME_NAMES)}. "
        "Cuando el usuario cuente que ha gastado o cobrado algo, apúntalo con add_transaction y confirma "
        "importe, categoría y fecha en una frase. Horus es su perro. "
        "Para consultas usa get_month_summary o list_transactions."
    )
