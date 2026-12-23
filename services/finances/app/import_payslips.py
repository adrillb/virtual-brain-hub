"""Carga inicial de nóminas y sueldos desde un JSON, enlazando cada nómina con su ingreso ya apuntado.

    .venv/bin/python -m app.import_payslips datos.json

Formato: {"payslips": [{"date", "kind", "payer", "gross_cents", "ss_cents", "irpf_cents", "received_cents", "note"}...],
          "salaries": [{"valid_from", "payer", "annual_cents", "payments"}...]}

Se puede repetir: salta las nóminas con la misma fecha y tipo y los sueldos con la misma fecha. No crea
ingresos: si no encuentra el de una nómina, la deja sin enlazar y lo dice.
"""

import json
import sys

from . import finance as fin
from . import payroll


def main(path: str) -> None:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    known = {(p["date"], p["kind"]) for p in fin.store.payslips()}
    added = 0
    for p in data.get("payslips", []):
        if (p["date"], p["kind"]) in known:
            continue
        free = [t for t in payroll.match(p["date"]) if t["linked_cents"] < t["cents"]]
        if not free:
            print(f"Nómina del {p['date']}: sin ingreso que enlazar")
        payroll.save_payslip({**p, "transaction_id": free[0]["id"] if free else None, "create_income": False})
        added += 1
    print(f"Nóminas: {added} nuevas, {len(data.get('payslips', [])) - added} ya estaban")

    dates = {s["valid_from"] for s in fin.store.salaries()}
    fresh = [s for s in data.get("salaries", []) if s["valid_from"] not in dates]
    for s in fresh:
        payroll.save_salary(s)
    print(f"Sueldos: {len(fresh)} nuevos")


if __name__ == "__main__":
    main(sys.argv[1])
