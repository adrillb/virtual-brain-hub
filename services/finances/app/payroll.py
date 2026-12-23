"""Nóminas y renta: previsión de lo que falta del año, estimación del IRPF y avisos.

La previsión se calcula al consultar y no se guarda. Dentro se trabaja en euros; la API usa céntimos.
"""

import calendar
import json
from datetime import date

from svc_common import ServiceError

from . import finance as fin
from . import tax, tax_rules

KINDS = ("month", "extra", "month_extra", "settlement", "other")
MONTHLY = ("month", "month_extra")
EXTRA_MONTHS = (6, 12)
MARGIN = 100            # euros de diferencia con los que se da el IRPF por ajustado

# Lo personal de cada año: importes en céntimos, salvo el % y los hijos. Vacío = 0 (o sin fijar, en el %).
AMOUNTS = ("pension_cents", "donations_cents", "deductions_cents", "other_income_cents", "other_withheld_cents",
           "savings_cents", "savings_withheld_cents")
EMPTY_YEAR = {"region": "galicia", "irpf_pct": None, "children": 0, **{k: 0 for k in AMOUNTS}}


def _bad(message: str) -> ServiceError:
    return ServiceError("invalid_arguments", message, 422)


def _day(value: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        raise _bad("La fecha no es válida")


def cents(euros: float) -> int:
    return round(euros * 100 + (1e-7 if euros >= 0 else -1e-7))


# --- Guardar -------------------------------------------------------------------------------

def save_payslip(p: dict) -> str:
    if p["kind"] not in KINDS:
        raise _bad("Tipo de nómina no válido")
    payer = p["payer"].strip()[:80]
    if not payer:
        raise _bad("Falta la empresa")
    amounts = {k: fin.check_cents(p[k], allow_zero=True) for k in ("gross_cents", "ss_cents", "irpf_cents", "received_cents")}
    if amounts["gross_cents"] == 0:
        raise _bad("Falta el bruto")
    if amounts["ss_cents"] + amounts["irpf_cents"] > amounts["gross_cents"]:
        raise _bad("La Seguridad Social y el IRPF suman más que el bruto")
    txn_id = fin.check_uuid(p["transaction_id"]) if p.get("transaction_id") else None
    create = bool(p.get("create_income")) and not txn_id
    if create and amounts["received_cents"] == 0:
        raise _bad("Falta lo ingresado en la cuenta")
    if txn_id and not any(t["id"] == txn_id for t in fin.store.list(category="salary")):
        raise _bad("Ese ingreso ya no existe")
    out = {"id": fin.check_uuid(p.get("id")), "date": _day(p["date"]), "kind": p["kind"], "payer": payer, **amounts,
           "transaction_id": txn_id, "note": str(p.get("note") or "").strip()[:200]}
    fin.store.save_payslip(out, create)
    return out["id"]


def save_salary(x: dict) -> str:
    if x["payments"] not in (12, 14):
        raise _bad("Las pagas deben ser 12 o 14")
    annual = fin.check_cents(x["annual_cents"], allow_zero=True)
    payer = x["payer"].strip()[:80]
    if annual and not payer:
        raise _bad("Falta la empresa")
    out = {"id": fin.check_uuid(x.get("id")), "valid_from": _day(x["valid_from"]), "payer": payer,
           "annual_cents": annual, "payments": x["payments"], "card": int(bool(x.get("card")) and annual > 0)}
    fin.store.save_salary(out)
    return out["id"]


def save_tax_year(year: int, data: dict) -> dict:
    if not 2000 <= year <= 2100:
        raise _bad("Año no válido")
    out = _personal(year)
    for k, v in data.items():
        if k in AMOUNTS:
            out[k] = fin.check_cents(v, allow_zero=True)
        elif k == "children":
            if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 15:
                raise _bad("Número de hijos no válido")
            out[k] = v
        elif k == "region":
            if v not in tax_rules.REGIONS:
                raise _bad("Comunidad no válida")
            out[k] = v
        elif k == "irpf_pct":
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 60):
                raise _bad("El % de IRPF no es válido")
            out[k] = v
        else:
            raise _bad(f"Dato desconocido: {k}")
    fin.store.save_tax_year(year, json.dumps(out))
    return out


def _personal(year: int) -> dict:
    return {**EMPTY_YEAR, **json.loads(fin.store.tax_years().get(year, "{}"))}


def match(day: str, exclude: str = "") -> list[dict]:
    """Ingresos de Nómina de ese mes, el más cercano primero, y cuánto tienen ya enlazado con otras nóminas."""
    _, start, end = fin.month_range(_day(day)[:7])
    linked: dict[str, int] = {}
    for p in fin.store.payslips():
        if p["transaction_id"] and p["id"] != exclude:
            linked[p["transaction_id"]] = linked.get(p["transaction_id"], 0) + p["received_cents"]
    target = date.fromisoformat(day)
    out = [{"id": t["id"], "date": t["date"], "cents": t["cents"], "note": t["note"], "linked_cents": linked.get(t["id"], 0)}
           for t in fin.store.list(start, end, category="salary")]
    return sorted(out, key=lambda t: (t["linked_cents"] >= t["cents"], abs((date.fromisoformat(t["date"]) - target).days)))


# --- Previsión -----------------------------------------------------------------------------

def _segments(salaries: list[dict], year: int, month: int) -> list[tuple[dict, float]]:
    """Sueldos vigentes en un mes con la parte de mes de cada uno (meses de 30 días, como las nóminas)."""
    last = calendar.monthrange(year, month)[1]
    first_day, last_day = date(year, month, 1), date(year, month, last)
    out = []
    for i, s in enumerate(salaries):
        start = date.fromisoformat(s["valid_from"])
        end = date.fromisoformat(salaries[i + 1]["valid_from"]) if i + 1 < len(salaries) else None
        if start > last_day or (end and end <= first_day):
            continue
        start = max(start, first_day)
        days = ((end - start).days if end and end <= last_day else (last_day - start).days + 1)
        if days > 0 and s["annual_cents"]:
            whole = start == first_day and not (end and end <= last_day)
            out.append((s, 1.0 if whole else min(days, 30) / 30))
    return out


def _forecast_month(salaries: list[dict], year: int, month: int) -> dict:
    """Bruto, extra y Seguridad Social previstos de un mes según el sueldo."""
    rules, _ = tax_rules.for_year(year)
    regular = extra = ss = 0.0
    for s, share in _segments(salaries, year, month):
        annual = s["annual_cents"] / 100
        regular += annual / s["payments"] * share
        ss += tax.social_security(rules, annual / 12, share)
    if month in EXTRA_MONTHS:
        # Paga extra: la parte de los últimos seis meses trabajada en la empresa.
        segments = [x for m in range(month - 5, month + 1) for x in _segments(salaries, year, m)]
        if (now := _segments(salaries, year, month)):
            payer = now[-1][0]["payer"]
            extra = sum(s["annual_cents"] / 100 / 14 * share / 6 for s, share in segments
                        if s["payments"] == 14 and s["payer"] == payer)
    payer = (_segments(salaries, year, month) or [({"payer": ""}, 0)])[-1][0]["payer"]
    return {"gross": regular + extra, "ss": ss, "extra": extra, "payer": payer}


def _year(year: int, payslips: list[dict], salaries: list[dict], personal: dict, today: date) -> dict:
    """Todo el año: lo cobrado, lo previsto y la renta que sale."""
    rules, rules_year = tax_rules.for_year(year, personal["region"])
    mine = [p for p in payslips if p["date"][:4] == str(year)]
    paid_months = {int(p["date"][5:7]) for p in mine if p["kind"] in MONTHLY}

    # % para lo que falta: el fijado a mano, el de la última nómina mensual o el que saldría del sueldo.
    monthly = [p for p in mine if p["kind"] in MONTHLY and p["gross_cents"]]
    current = round(monthly[-1]["irpf_cents"] / monthly[-1]["gross_cents"] * 100, 2) if monthly else None
    plan = {m: _forecast_month(salaries, year, m) for m in range(1, 13) if m not in paid_months}
    plan = {m: f for m, f in plan.items() if f["gross"] > 0}
    if personal["irpf_pct"] is not None:
        rate = personal["irpf_pct"]
    elif current is not None:
        rate = current
    else:
        whole = [s for s in salaries if s["valid_from"] <= f"{year}-12-31" and s["annual_cents"]]
        annual = whole[-1]["annual_cents"] / 100 if whole else 0
        rate = tax.withholding_rate(rules, annual, tax.social_security(rules, annual / 12) * 12, personal["children"])

    months, missing = [], []
    by_payer: dict[str, float] = {}
    for m in range(1, 13):
        rows = [p for p in mine if int(p["date"][5:7]) == m]
        row = {k: sum(p[f"{k}_cents"] for p in rows) / 100 for k in ("gross", "ss", "irpf", "received")}
        for p in rows:
            by_payer[p["payer"]] = by_payer.get(p["payer"], 0) + p["gross_cents"] / 100
        f = plan.get(m)
        late = f is not None and (year, m) < (today.year, today.month)
        if late:
            missing.append(f"{year}-{m:02d}")
        expected = None
        if f:
            irpf = f["gross"] * rate / 100
            expected = {"gross": f["gross"], "ss": f["ss"], "irpf": irpf, "net": f["gross"] - f["ss"] - irpf,
                        "payer": f["payer"], "extra": f["extra"] > 0, "late": late}
            by_payer[f["payer"]] = by_payer.get(f["payer"], 0) + f["gross"]
        months.append({"month": f"{year}-{m:02d}", **row, "net": row["gross"] - row["ss"] - row["irpf"], "expected": expected})

    def total(key: str) -> float:
        return sum(m[key] + (m["expected"][key] if m["expected"] else 0) for m in months)

    gross, ss, withheld_work = total("gross"), total("ss"), total("irpf")
    euros = {k: personal[k] / 100 for k in AMOUNTS}
    steps = tax.income_tax(rules, gross, ss, other=euros["other_income_cents"], savings=euros["savings_cents"],
                           pension=euros["pension_cents"], children=personal["children"],
                           donations=euros["donations_cents"], deductions=euros["deductions_cents"])
    withheld = withheld_work + euros["other_withheld_cents"] + euros["savings_withheld_cents"]
    result = steps["tax"] - withheld
    pending = sum(m["expected"]["gross"] for m in months if m["expected"])
    already = withheld - sum(m["expected"]["irpf"] for m in months if m["expected"])
    status = "below" if cents(result) > MARGIN * 100 else "above" if cents(result) < -MARGIN * 100 else "even"
    return {
        "year": year, "rules_year": rules_year, "notes": [n for n in (rules["note"], rules["region_note"]) if n and rules_year == year],
        # Un año anterior a las primeras cifras cargadas: se enseñan las nóminas, no una renta inventada.
        "estimated": rules_year <= year, "past": year < today.year, "region_name": rules["region_name"],
        "status": status, "result": result, "rate": current if current is not None else rate,
        "keep_rate": max(0.0, (steps["tax"] - already) / pending * 100) if pending > 0 else None,
        "gross": gross, "ss": ss, "net": gross - ss - withheld_work, "tax": steps["tax"], "withheld": withheld,
        "marginal": steps["marginal"], "steps": steps, "months": months, "missing": missing,
        "must_declare": tax.must_declare(rules, list(by_payer.values()), euros["other_income_cents"], euros["savings_cents"]),
        "payers": len([v for v in by_payer.values() if v > 0]),
    }


_MONEY = {"result", "gross", "ss", "irpf", "received", "net", "tax", "withheld", "reduction", "expenses", "other", "pension",
          "base", "min_state", "min_region", "state", "region", "low_wage", "donations", "deductions", "savings_tax"}


def _to_cents(value):
    """Pasa a céntimos los importes de la respuesta; los % se quedan con dos decimales."""
    if isinstance(value, list):
        return [_to_cents(v) for v in value]
    if isinstance(value, dict):
        return {(f"{k}_cents" if k in _MONEY and isinstance(v, (int, float)) else k):
                (cents(v) if k in _MONEY and isinstance(v, (int, float))
                 else round(v, 4) if isinstance(v, float) else _to_cents(v)) for k, v in value.items()}
    return value


def view(year: int = 0) -> dict:
    today = fin.today()
    year = year or today.year
    if not 2000 <= year <= 2100:
        raise _bad("Año no válido")
    payslips, salaries = fin.store.payslips(), fin.store.salaries()
    known = {int(p["date"][:4]) for p in payslips} | {today.year}
    if any(s["annual_cents"] for s in salaries[-1:]):
        known.add(today.year + 1)
    years = [_year(y, payslips, salaries, _personal(y), today) for y in sorted(known | {year})]
    current = next(y for y in years if y["year"] == year)

    # Ingresos que no coinciden con sus nóminas: falta el finiquito, o el importe está mal.
    groups: dict[str, dict] = {}
    for p in payslips:
        if p["transaction_id"] and p["income_cents"] is not None:
            g = groups.setdefault(p["transaction_id"], {"date": p["date"], "income_cents": p["income_cents"], "received_cents": 0})
            g["received_cents"] += p["received_cents"]
    mismatches = [g for g in groups.values() if g["income_cents"] != g["received_cents"] and g["date"][:4] == str(year)]

    # Ingresos de Nómina sin su nómina: a ese año le falta sueldo y la renta no es buena.
    linked = set(groups)
    unlinked = [{"date": t["date"], "cents": t["cents"]} for t in fin.store.list(f"{year}-01-01", f"{year}-12-31", category="salary")
                if t["id"] not in linked]
    card_payers = sorted({s["payer"] for s in salaries if s["card"]})

    return {
        "today": today.isoformat(),
        "current": _to_cents(current),
        "payslips": [{**p, "net_cents": p["gross_cents"] - p["ss_cents"] - p["irpf_cents"],
                      "card": p["payer"] in card_payers}
                     for p in payslips if p["date"][:4] == str(year)],
        "payers": list(dict.fromkeys([p["payer"] for p in reversed(payslips)] + [s["payer"] for s in salaries if s["payer"]])),
        "mismatches": mismatches,
        "unlinked": sorted(unlinked, key=lambda t: t["date"]),
        "card_payers": card_payers,
        "salaries": salaries,
        "personal": _personal(year),
        "years": [_to_cents({k: y[k] for k in ("year", "estimated", "result", "gross", "net", "tax", "withheld")}) for y in years],
    }
