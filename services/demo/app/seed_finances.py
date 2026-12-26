"""Finanzas inventadas: tres años de movimientos, plan, deudas, bucket list, nóminas y renta.

Se guarda con las funciones del propio servicio; solo se tocan a mano las fechas de alta, para que no parezca que
todo se apuntó hoy. El azar lleva semilla: el mismo día sale siempre lo mismo.
"""

import calendar
import random
import uuid
from datetime import date, timedelta

from .runtime import load

FARO, NORTE = "Talleres Faro", "Nube Norte"
BUDGETS = {"groceries": 32000, "eating_out": 16000, "fuel": 11000, "vehicles": 22000, "entertainment": 7000, "clothes": 6000,
           "health": 4500, "sports": 4500, "transport": 3000, "gifts": 6000, "travel": 16000, "horus": 6000, "taxes": 2000}

# Compras sueltas: categoría, probabilidad por día, mínimo y máximo en euros, notas.
RANDOM = [
    ("groceries", .27, 14, 62, ["Compra semanal", "Fruta y verdura", "Supermercado", "Panadería", "Pescadería"]),
    ("eating_out", .18, 9, 34, ["Menú del día", "Cena con amigos", "Pizza", "Café y tostada", "Tapas"]),
    ("fuel", .045, 38, 58, ["Gasolina"]),
    ("transport", .06, 2, 14, ["Autobús", "Metro", "Parquímetro"]),
    ("entertainment", .035, 8, 32, ["Cine", "Concierto", "Libro", "Museo"]),
    ("clothes", .028, 18, 75, ["Zapatillas", "Camisetas", "Abrigo", "Pantalón"]),
    ("health", .03, 6, 48, ["Farmacia", "Peluquería", "Dentista", "Fisio"]),
    ("gifts", .015, 15, 55, ["Regalo de cumpleaños", "Flores"]),
    ("horus", .03, 12, 46, ["Pienso", "Veterinario", "Juguetes"]),
    ("house", .012, 12, 70, ["Menaje", "Bombillas", "Productos de limpieza"]),
]
# Lo de cada mes: día, categoría, euros, nota (y cuánto puede variar).
MONTHLY = [
    (1, "house", 780, "Alquiler", 0), (4, "house", 62, "Luz", 16), (6, "house", 35, "Internet", 0), (9, "house", 21, "Agua", 5),
    (3, "sports", 34.90, "Gimnasio", 0), (12, "entertainment", 12.99, "Series", 0), (15, "entertainment", 6.99, "Música", 0),
]
# Lo de una vez al año: mes, día, categoría, euros, nota.
YEARLY = [
    (1, 7, "clothes", 96, "Rebajas"), (2, 14, "eating_out", 58, "Cena de San Valentín"), (3, 20, "vehicles", 285, "Seguro del coche"),
    (4, 5, "travel", 240, "Escapada de Semana Santa"), (5, 11, "vehicles", 46, "ITV"), (6, 25, "taxes", 118, "Renta"),
    (7, 3, "travel", 310, "Vuelos de verano"), (8, 9, "travel", 465, "Hotel de la playa"), (9, 12, "vehicles", 190, "Cambio de aceite y frenos"),
    (10, 8, "taxes", 62, "Impuesto de circulación"), (11, 27, "gifts", 84, "Regalos por adelantado"), (12, 20, "gifts", 62, "Regalos de Navidad"),
]


def _month_day(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def seed() -> None:
    folder = "services/finances"
    fin, planning, payroll, tax, tax_rules, st = (
        load(folder, m) for m in ("finance", "planning", "payroll", "tax", "tax_rules", "settings"))
    store, today = fin.store, fin.today()
    rng = random.Random(7)
    new_id = lambda: str(uuid.UUID(int=rng.getrandbits(128), version=4))  # noqa: E731
    cents = lambda euros: round(euros * 100)  # noqa: E731
    first = date(today.year - 2, 1, 1)
    this_month = today.strftime("%Y-%m")
    months = []
    m = first
    while m <= today:
        months.append(m)
        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)

    # --- Deudas y bucket list (antes que los movimientos que se enlazan a ellas)
    car, trip, brother = new_id(), new_id(), new_id()
    planning.save_debt({"id": car, "creditor": "Banco (coche)", "initial_cents": 540000, "note": "Se paga el día 5"})
    planning.save_debt({"id": trip, "creditor": "Marta", "initial_cents": 35000, "note": "Los billetes del viaje"})
    planning.save_debt({"id": brother, "creditor": "Mi hermano", "initial_cents": 20000, "note": "La bici de segunda mano"})
    japan, camera, diving, bike = new_id(), new_id(), new_id(), new_id()
    planning.save_goal({"id": japan, "name": "Viaje a Japón", "price_cents": 320000})
    planning.save_goal({"id": camera, "name": "Cámara de fotos", "price_cents": 65000})
    planning.save_goal({"id": bike, "name": "Aprender a hacer cerámica", "price_cents": 0})
    planning.save_goal({"id": diving, "name": "Curso de buceo", "price_cents": 39000, "done": True})

    # --- Movimientos
    txns: list[dict] = []

    def add(day: date, category: str, euros: float, note: str = "", kind: str = "expense", **links) -> None:
        if first <= day <= today:
            txns.append({"id": new_id(), "date": day.isoformat(), "type": kind, "category": category,
                         "cents": max(1, cents(euros)), "note": note, **links})

    for i, m in enumerate(months):
        on = lambda day: _month_day(m.year, m.month, day)  # noqa: B023, E731
        for day, category, euros, note, spread in MONTHLY:
            if note == "Alquiler" and m.year == first.year:
                euros = 750
            add(on(day), category, euros + rng.uniform(-spread, spread), note)
        if m >= date(today.year - 1, 2, 1):
            add(on(5), "vehicles", 150, "Letra del coche", debt_id=car)
        add(on(2), "parking", 65, "Alquiler de la plaza", "income")
        if rng.random() < .3:
            add(on(rng.randint(8, 26)), "other_income", rng.uniform(15, 90), rng.choice(["Venta de segunda mano", "Devolución", "Reparto de la cena"]), "income")
        goal = diving if i < 4 else camera if i < 10 else japan
        add(on(10), "to_savings", {diving: 97.5, camera: 108.4, japan: 120}[goal], "", "set_aside", goal_id=goal)
        add(on(10), "to_savings", 60, "Colchón", "set_aside")
        add(on(11), "to_investment", 150 if m.year < today.year else 200, "Fondo indexado", "set_aside")
    for year in range(first.year, today.year + 1):
        for month, day, category, euros, note in YEARLY:
            add(date(year, month, day), category, euros * rng.uniform(.92, 1.08), note)
    day = first
    while day <= today:
        for category, chance, low, high, notes in RANDOM:
            if rng.random() < chance:
                add(day, category, rng.uniform(low, high), rng.choice(notes))
        day += timedelta(days=1)
    add(today, "eating_out", 2.6, "Café y tostada")
    add(today - timedelta(days=1), "groceries", 31.45, "Compra semanal")
    # Por repartir: el importe definitivo aún no se sabe.
    add(today - timedelta(days=2), "eating_out", 86.4, "Cena del grupo", split_pending=True)
    add(today - timedelta(days=9), "travel", 128, "Casa rural entre cinco", split_pending=True)
    # Un pago enlazado y otros apuntados a mano, para ver los dos casos.
    add(today - timedelta(days=20), "travel", 60, "Pago a Marta", debt_id=trip)
    # Que este mes haya una categoría pasada de presupuesto y otra cerca, sea el día que sea.
    for category, share, note in (("eating_out", 1.12, "Comida de celebración"), ("entertainment", .87, "Entradas de teatro")):
        spent = sum(t["cents"] for t in txns if t["category"] == category and t["date"].startswith(this_month))
        gap = BUDGETS[category] * share - spent
        if gap > 100:
            add(max(today.replace(day=1), today - timedelta(days=3)), category, gap / 100, note)
    store.upsert([fin.validate(t) for t in txns])
    for debt, ago, euros, note in ((trip, 75, 100, "Transferencia"), (trip, 45, 80, "En mano"),
                                   (brother, 160, 120, ""), (brother, 130, 80, "Último pago")):
        planning.save_payment({"id": new_id(), "debt_id": debt, "date": (today - timedelta(days=ago)).isoformat(),
                               "cents": cents(euros), "note": note})

    # --- Presupuestos, gastos fijos y objetivos, con algún cambio por el camino
    start, last_year, year_start = first.strftime("%Y-%m"), f"{today.year - 1}-01", f"{today.year}-01"
    for category, amount in BUDGETS.items():
        planning.set_plan("budget", category, amount, start)
    planning.set_plan("budget", "groceries", 28000, start)
    planning.set_plan("budget", "groceries", BUDGETS["groceries"], year_start)
    for name, amount in (("Alquiler", 75000), ("Luz", 8000), ("Internet", 3500), ("Agua", 2200)):
        planning.set_plan("fixed", name, amount, start)
    planning.set_plan("fixed", "Alquiler", 78000, last_year)
    planning.set_plan("target", "savings", 18000, start)
    planning.set_plan("target", "investment", 15000, start)
    planning.set_plan("target", "investment", 20000, year_start)

    _payroll(fin, payroll, tax, tax_rules, today, rng, new_id)
    st.update({"budget_alerts": {"thresholds": [80, 100]}, "log_reminder": {"days": 3, "time": "21:00"},
               "split_reminder": {"weekday": 6, "time": "20:00"}, "categories": {"names": {"horus": "Mascota"}}})
    store._exec("UPDATE transactions SET created_at = date || 'T09:00:00+00:00', updated_at = date || 'T09:00:00+00:00'")
    store._exec("UPDATE transactions SET source = 'telegram' WHERE type = 'expense' AND abs(random()) % 5 = 0")


def _payroll(fin, payroll, tax, tax_rules, today: date, rng: random.Random, new_id) -> None:
    """Dos empresas (con finiquito y cambio de sueldo), pagas extra, un bonus y los casos que la pantalla avisa."""
    year = today.year
    jobs = [(date(year - 2, 1, 1), FARO, 29000, 12, False), (date(year - 1, 9, 1), NORTE, 36500, 14, True),
            (date(year, 1, 1), NORTE, 41000, 14, True)]
    for start, payer, annual, payments, card in jobs:
        payroll.save_salary({"id": new_id(), "valid_from": start.isoformat(), "payer": payer, "annual_cents": annual * 100,
                             "payments": payments, "card": card})
    for y, extra in ((year - 2, {"donations_cents": 6000}), (year - 1, {"pension_cents": 60000, "donations_cents": 12000}),
                     (year, {"pension_cents": 90000, "donations_cents": 12000, "savings_cents": 14500, "savings_withheld_cents": 2755,
                             "deductions_cents": 5000})):
        payroll.save_tax_year(y, {"region": "madrid", **extra})

    def income(day: date, amount: int, note: str) -> str:
        tid = new_id()
        fin.store.upsert([fin.validate({"id": tid, "date": day.isoformat(), "type": "income", "category": "salary",
                                        "cents": amount, "note": note})])
        return tid

    def slip(day: date, kind: str, payer: str, gross: float, ss: float, rate: float, card: float = 0, note: str = "",
             link: str | None = None, create: bool = True) -> int:
        amounts = {"gross_cents": round(gross * 100), "ss_cents": round(ss * 100), "irpf_cents": round(gross * rate)}
        received = amounts["gross_cents"] - amounts["ss_cents"] - amounts["irpf_cents"] - round(card * 100)
        payroll.save_payslip({"id": new_id(), "date": day.isoformat(), "kind": kind, "payer": payer, **amounts,
                              "received_cents": received, "note": note, "transaction_id": link,
                              "create_income": create and link is None})
        return received

    for y in range(year - 2, year + 1):
        rules, _ = tax_rules.for_year(y, "madrid")
        for m in range(1, 13):
            day = date(y, m, 1)     # a primeros: así el mes en curso siempre tiene su ingreso
            if day > today:
                break
            _, payer, annual, payments, card = [j for j in jobs if j[0] <= day][-1]
            ss = tax.social_security(rules, annual / 12)
            # Este año la empresa retiene algo menos de la cuenta: así la renta sale a pagar y hay consejo.
            rate = tax.withholding_rate(rules, annual, ss * 12) - (4 if y == year else 0)
            gross = annual / payments
            spent = round(rng.uniform(20, 95), 2) if card else 0
            if (y, m) == (year - 1, 2):                 # ingreso sin su nómina
                income(day, round((gross - ss - gross * rate / 100) * 100), "Nómina de febrero")
            elif (y, m) == (year - 1, 5):               # el ingreso no cuadra con la nómina
                net = round(gross * 100) - round(ss * 100) - round(gross * rate)
                slip(day, "month", payer, gross, ss, rate, note="Con atrasos", link=income(day, net + 4500, "Nómina de mayo"))
            elif (y, m) == (year - 1, 8):               # última nómina y finiquito, en un solo ingreso
                parts = [("month", gross, ss), ("settlement", 1180, 74)]
                total = sum(round(g * 100) - round(s * 100) - round(g * rate) for _, g, s in parts)
                tid = income(day, total, "Nómina y finiquito")
                for kind, g, s in parts:
                    slip(day, kind, payer, g, s, rate, link=tid)
            elif payments == 14 and m == 12 and y == year - 1:   # paga extra aparte, solo de los meses trabajados
                slip(date(y, m, 18), "extra", payer, gross * 4 / 6, 0, rate, note="Paga de Navidad")
                slip(day, "month", payer, gross, ss, rate, spent)
            elif payments == 14 and m in (6, 12):
                slip(day, "month_extra", payer, gross * 2, ss, rate, spent, note="Con la paga extra")
            else:
                # La primera de todas no tiene su ingreso enlazado.
                slip(day, "month", payer, gross, ss, rate, spent, create=(y, m) != (year - 2, 1))
            if (y, m) == (year, 3):
                slip(date(y, 3, 28), "other", payer, 900, 58.5, rate, note="Bonus por objetivos")
