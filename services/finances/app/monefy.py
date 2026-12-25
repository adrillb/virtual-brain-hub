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
        cat = categories.resolve(row[i_cat], kind)
        if not cat and kind == "expense" and (cat := categories.resolve(row[i_cat], "set_aside")):
            kind = "set_aside"                  # Savings / Investments en negativo: lo apartado (export propio)
        note = row[i_note].strip() if i_note is not None and i_note < len(row) else ""
        if cat == "vehicles" and categories.is_fuel(note):
            cat = "fuel"                        # Monefy no separa el combustible: así no se duplica al reimportar
        items.append({
            "date": f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}",
            "type": kind,
            "category": cat or categories.fallback(kind),
            "cents": round(abs(amount) * 100),
            "note": note,
        })
    return items



def export(items: list[dict], account: str = "Cash", currency: str = "GBP") -> str:
    """CSV idéntico al que exporta Monefy (el que lee parse), comprobado con un export real:
    UTF-8 sin BOM, saltos CRLF sin salto final, cuenta "Cash" y moneda "GBP" (la que tenía la app;
    los importes son euros), importes sin ceros sobrantes (-20, -7.3, -5.75) y con coma de miles
    ("-1,359.49", entre comillas), gastos en negativo, ordenado por fecha y nombres de Monefy.
    Lo apartado a Ahorro o Inversión sale en negativo como Savings o Investments."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(["date", "account", "category", "amount", "currency", "converted amount", "currency", "description"])
    monefy_names = {cid: (aliases[0] if aliases else name) for cid, name, aliases, _ in categories.ALL}
    for t in sorted(items, key=lambda t: (t["date"], t.get("created_at", ""))):
        y, m, d = t["date"].split("-")
        amount = t["cents"] / 100 * (1 if t["type"] == "income" else -1)
        text = f"{amount:,.2f}".rstrip("0").rstrip(".")
        w.writerow([f"{d}/{m}/{y}", account, monefy_names.get(t["category"], t["category"]), text, currency,
                    text, currency, t.get("note", "")])
    return out.getvalue().removesuffix("\r\n")
