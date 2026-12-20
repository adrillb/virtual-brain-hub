"""Lectura del CSV exportado de Monefy.

Formato: date,account,category,amount,currency,converted amount,currency,description
Fechas dd/mm/yyyy, punto decimal, gastos en negativo. Los importes se toman tal cual como euros:
no se convierten divisas.
"""

import csv
import io
import re

from svc_common import ServiceError

from . import categories


def parse(text: str) -> list[dict]:
    text = text.lstrip("\ufeff")
    sample = text[:4096]
    delimiter = max([",", ";", "\t"], key=sample.count)
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    if not rows:
        return []
    header = [h.strip().lower() for h in rows[0]]
    try:
        i_date, i_cat, i_amount = header.index("date"), header.index("category"), header.index("amount")
    except ValueError:
        raise ServiceError("invalid_csv", "No parece un CSV de Monefy (faltan date, category o amount)", 422)
    i_note = header.index("description") if "description" in header else None

    items = []
    for row in rows[1:]:
        if len(row) <= max(i_date, i_cat, i_amount):
            continue
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", row[i_date].strip())
        try:
            amount = float(re.sub(r"[^\d.\-]", "", row[i_amount]))
        except ValueError:
            continue
        if not m or amount == 0:
            continue
        kind = "income" if amount > 0 else "expense"
        items.append({
            "date": f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}",
            "type": kind,
            "category": categories.resolve(row[i_cat], kind) or categories.fallback(kind),
            "cents": round(abs(amount) * 100),
            "note": row[i_note].strip() if i_note is not None and i_note < len(row) else "",
        })
    return items
