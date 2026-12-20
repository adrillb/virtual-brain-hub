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
    ("salary", "Salario", ["Salary"]),
    ("savings", "Ahorros", ["Savings", "Deposits"]),
    ("other_income", "Otros", ["Other"]),
]

ALL = [(cid, name, aliases, "expense") for cid, name, aliases in EXPENSE] + [
    (cid, name, aliases, "income") for cid, name, aliases in INCOME
]
NAMES = {cid: name for cid, name, _, _ in ALL}
KINDS = {cid: kind for cid, _, _, kind in ALL}


def resolve(value: str, kind: str | None = None) -> str | None:
    """Acepta el ID, el nombre en español o el nombre de Monefy (sin distinguir mayúsculas)."""
    v = value.strip().lower()
    for cid, name, aliases, k in ALL:
        if kind and k != kind:
            continue
        if v in {cid, name.lower(), *(a.lower() for a in aliases)}:
            return cid
    return None


def fallback(kind: str) -> str:
    return EXPENSE[-1][0] if kind == "expense" else INCOME[-1][0]
