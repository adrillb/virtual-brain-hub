"""Cálculo del IRPF: funciones puras, sin base de datos ni fecha actual. Importes en euros."""

import math


def scale(base: float, brackets: list[tuple[float, float]]) -> float:
    total = 0.0
    for i, (start, rate) in enumerate(brackets):
        if base <= start:
            break
        end = brackets[i + 1][0] if i + 1 < len(brackets) else math.inf
        total += (min(base, end) - start) * rate
    return total


def marginal(base: float, brackets: list[tuple[float, float]]) -> float:
    return next((rate for start, rate in reversed(brackets) if base >= start), 0.0)


def work_reduction(net: float, rules: dict) -> float:
    for limit, amount, slope, start in rules["work_reduction"]:
        if net <= limit:
            return amount - slope * (net - start)
    return 0.0


def _children(n: int, amounts: list[float]) -> float:
    return sum(amounts[min(i, len(amounts) - 1)] for i in range(n))


def _donations(euros: float, rules: dict) -> float:
    """Donativos a entidades acogidas a la Ley 49/2002: un % de los primeros euros y otro del resto."""
    first, high, low = rules["donations"]
    return min(euros, first) * high + max(0, euros - first) * low


def income_tax(rules: dict, gross: float, ss: float, *, other: float = 0, savings: float = 0, pension: float = 0,
               children: int = 0, donations: float = 0, deductions: float = 0) -> dict:
    """IRPF de un año completo, con cada paso para poder enseñarlo."""
    net = max(0.0, gross - ss)
    reduction = 0.0 if other > rules["work_reduction_other_max"] else work_reduction(net, rules)
    expenses = min(rules["work_expenses"], max(0.0, net - reduction))
    pension = min(pension, rules["pension_max"])
    base = max(0.0, net - reduction - expenses + other - pension)

    min_state = rules["min_state"] + _children(children, rules["children_state"])
    min_region = rules["min_region"] + _children(children, rules["children_region"])
    state = max(0.0, scale(base, rules["state"]) - scale(min_state, rules["state"]))
    region = max(0.0, scale(base, rules["region"]) - scale(min_region, rules["region"]))
    general = state + region

    low_wage = low_wage_deduction(rules, gross, general)
    donated = min(_donations(donations, rules), general - low_wage)
    extra = min(deductions, general - low_wage - donated)
    savings_tax = scale(savings, rules["savings"])
    return {
        "gross": gross, "ss": ss, "net": net, "reduction": reduction, "expenses": expenses, "other": other,
        "pension": pension, "base": base, "min_state": min_state, "min_region": min_region,
        "state": state, "region": region, "low_wage": low_wage, "donations": donated, "deductions": extra,
        "savings_tax": savings_tax, "tax": general - low_wage - donated - extra + savings_tax,
        "marginal": marginal(base, rules["state"]) + marginal(base, rules["region"]) if general else 0.0,
    }


def low_wage_deduction(rules: dict, gross: float, tax: float) -> float:
    if gross <= 0:
        return 0.0
    amount = rules["low_wage_max"] - .2 * max(0.0, gross - rules["low_wage_from"])
    return min(tax, max(0.0, amount))


def withholding_rate(rules: dict, gross: float, ss: float, children: int = 0) -> float:
    """% que retendría la empresa con ese sueldo anual: el algoritmo de la AEAT, simplificado (escala
    estatal × 2 y truncado a dos decimales)."""
    if gross <= 0:
        return 0.0
    net = max(0.0, gross - ss)
    base = max(0.0, net - work_reduction(net, rules) - rules["work_expenses"])
    minimum = rules["min_state"] + _children(children, rules["children_state"])
    tax = 2 * max(0.0, scale(base, rules["state"]) - scale(minimum, rules["state"]))
    tax -= low_wage_deduction(rules, gross, tax)
    return math.floor(tax / gross * 10000 + 1e-9) / 100


def social_security(rules: dict, monthly: float, share: float = 1.0) -> float:
    """Cotización del trabajador en un mes: `monthly` es el sueldo anual entre 12 y `share`, la parte
    trabajada del mes. Las pagas extra ya están repartidas en `monthly`."""
    top = rules["ss_max_base"]
    total = min(monthly, top) * rules["ss_rate"]
    steps = rules["solidarity"]
    for i, (start, rate) in enumerate(steps):
        low = top * (1 + start)
        high = top * (1 + steps[i + 1][0]) if i + 1 < len(steps) else math.inf
        total += max(0.0, min(monthly, high) - low) * rate
    return total * share


def must_declare(rules: dict, by_payer: list[float], other: float = 0, savings: float = 0) -> bool:
    gross = sum(by_payer)
    second = gross - max(by_payer, default=0)
    limit = rules["declare_limit_payers"] if second > rules["declare_second_payer"] else rules["declare_limit"]
    return gross > limit or other > 1000 or savings > 1600
