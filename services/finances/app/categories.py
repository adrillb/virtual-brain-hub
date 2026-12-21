"""Categorías. Los IDs coinciden con los de la app (web/spa/src/money/categories.ts),
que es donde viven los iconos y colores."""

EXPENSE = [
    ("toiletry", "Higiene", ["Toiletry"]),
    ("vehicles", "Vehículos", ["Vehículos", "Car"]),
    ("clothes", "Ropa", ["Clothes"]),
    ("sports", "Deporte", ["Sports"]),
    ("entertainment", "Ocio", ["Entertainment"]),
    ("taxes", "Impuestos", ["Taxes"]),
    ("travel", "Viajes", ["Travel", "Taxi"]),
    ("groceries", "Supermercado", ["Groceries"]),
    ("gifts", "Regalos", ["Gifts"]),
    ("health", "Salud", ["Health"]),
    ("transport", "Transporte", ["Transport"]),
    ("house", "Casa", ["House"]),
    ("horus", "Horus", ["Horus", "Pets"]),
    ("eating_out", "Comer fuera", ["Eating out"]),
]

INCOME = [
    ("salary", "Nómina", ["Salary", "Paycheck", "Nomina"]),
    ("parking", "Parking", ["Parking"]),
    ("other_income", "Otros", ["Other", "Data collector", "Savings", "Deposits", "Edenred"]),
]

# Dinero que se aparta: no es gasto, pero sale de lo que sobra en el mes.
SET_ASIDE = [
    ("to_savings", "Ahorro", ["Savings", "Ahorro"]),
    ("to_investment", "Inversión", ["Investments", "Investment", "Inversion"]),
]

ALL = (
    [(cid, name, aliases, "expense") for cid, name, aliases in EXPENSE]
    + [(cid, name, aliases, "income") for cid, name, aliases in INCOME]
    + [(cid, name, aliases, "set_aside") for cid, name, aliases in SET_ASIDE]
)
NAMES = {cid: name for cid, name, _, _ in ALL}
KINDS = {cid: kind for cid, _, _, kind in ALL}
# Objetivos de apartado: clave del plan -> categoría
TARGETS = {"savings": "to_savings", "investment": "to_investment"}


DEFAULT_NAMES = dict(NAMES)


def apply_names(overrides: dict[str, str]) -> None:
    """Nombres elegidos en Ajustes (NAMES se usa en todo el servicio: resúmenes, alertas, bot)."""
    NAMES.clear()
    NAMES.update({cid: overrides.get(cid) or name for cid, name in DEFAULT_NAMES.items()})


def resolve(value: str, kind: str | None = None) -> str | None:
    """Acepta el ID, el nombre (el de siempre o el elegido en Ajustes) o el de Monefy, sin mayúsculas."""
    v = value.strip().lower()
    for cid, name, aliases, k in ALL:
        if kind and k != kind:
            continue
        if v in {cid, name.lower(), NAMES[cid].lower(), *(a.lower() for a in aliases)}:
            return cid
    return None


def fallback(kind: str) -> str:
    return {"expense": EXPENSE[-1][0], "income": INCOME[-1][0], "set_aside": SET_ASIDE[0][0]}[kind]
