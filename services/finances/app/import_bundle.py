"""Carga datos históricos desde un JSON (p. ej. sacado del Google Sheet) directamente en la base.

    .venv/bin/python -m app.import_bundle datos.json

Formato:
  {"transactions": [{"date", "type", "category", "cents", "note"}...],   # se deduplican por contenido
   "plan": [{"kind", "key", "cents", "valid_from"}...],
   "debts": [{"creditor", "initial_cents", "note", "payments": [{"date", "cents", "note"}...]}...]}

Se puede ejecutar dos veces: los movimientos no se duplican, el plan se sobrescribe y las deudas
se saltan si ya existe una con el mismo acreedor.
"""

import json
import sys
import uuid

from . import finance as fin
from . import planning


def main(path: str) -> None:
    data = json.loads(open(path, encoding="utf-8").read())
    items = [fin.validate(t) for t in data.get("transactions", [])]
    imported, skipped = fin.store.import_dedup(items, source="sheet")
    print(f"Movimientos: {imported} nuevos, {skipped} ya estaban")

    for p in data.get("plan", []):
        planning.set_plan(p["kind"], p["key"], p["cents"], p["valid_from"])
    print(f"Plan: {len(data.get('plan', []))} valores")

    existing = {d["creditor"] for d in fin.store.debts()}
    for d in data.get("debts", []):
        if d["creditor"] in existing:
            print(f"Deuda con {d['creditor']}: ya existe, se salta")
            continue
        debt_id = str(uuid.uuid4())
        planning.save_debt({"id": debt_id, **d})
        for p in d.get("payments", []):
            planning.save_payment({"debt_id": debt_id, **p})
        print(f"Deuda con {d['creditor']}: {len(d.get('payments', []))} pagos")


if __name__ == "__main__":
    main(sys.argv[1])
