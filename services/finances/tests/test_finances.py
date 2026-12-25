import uuid

import pytest
from fastapi.testclient import TestClient

from app import finance as fin
from app.main import app

OWNER, OTHER = "1", "2"
client = TestClient(app)


def h(user=OWNER):
    return {"X-Internal-Token": "test-token", "X-User-Id": user}


@pytest.fixture(autouse=True)
def clean_db():
    fin.store._conn.execute("DELETE FROM transactions")
    fin.store._conn.execute("DELETE FROM meta")
    from app import categories
    categories.apply_names({})
    fin.store._conn.commit()


def txn(**kw):
    return {"id": str(uuid.uuid4()), "date": "2026-12-05", "type": "expense",
            "category": "groceries", "cents": 1250, "note": "", **kw}


def test_requires_internal_token_and_owner():
    assert client.get("/api/transactions").status_code == 401
    assert client.get("/api/transactions", headers=h(OTHER)).status_code == 403
    assert client.get("/api/transactions", headers=h()).status_code == 200


def test_upsert_is_idempotent_and_delete_sticks():
    t = txn()
    for _ in range(2):
        assert client.post("/api/transactions", json={"transactions": [t]}, headers=h()).status_code == 200
    rows = client.get("/api/transactions", headers=h()).json()["transactions"]
    assert len(rows) == 1 and rows[0]["cents"] == 1250

    assert client.post("/api/transactions/delete", json={"ids": [t["id"]]}, headers=h()).json()["deleted"] == 1
    # Un reenvío tardío desde la cola no resucita lo borrado.
    client.post("/api/transactions", json={"transactions": [t]}, headers=h())
    assert client.get("/api/transactions", headers=h()).json()["transactions"] == []


@pytest.mark.parametrize("bad", [
    {"category": "salary"},          # categoría de ingreso en un gasto
    {"cents": 0},
    {"cents": -5},
    {"date": "05/12/2026"},
    {"id": "no-uuid"},
    {"type": "transfer"},
])
def test_validation(bad):
    r = client.post("/api/transactions", json={"transactions": [txn(**bad)]}, headers=h())
    assert r.status_code == 422


def test_summary():
    client.post("/api/transactions", json={"transactions": [
        txn(cents=1000), txn(cents=500), txn(category="horus", cents=300),
        txn(type="income", category="salary", cents=200000),
        txn(date="2026-11-30", cents=9999),
    ]}, headers=h())
    s = client.get("/api/summary?month=2026-12", headers=h()).json()
    assert s["expense_cents"] == 1800 and s["income_cents"] == 200000 and s["balance_cents"] == 198200
    assert s["by_category"][1] == {"category": "groceries", "name": "Supermercado", "type": "expense",
                                   "cents": 1500, "count": 2}


CSV = """date,account,category,amount,currency,converted amount,currency,description
05/12/2026,Cash,Groceries,-12.50,GBP,-12.50,GBP,Mercadona
05/12/2026,Cash,Groceries,-12.50,GBP,-12.50,GBP,Mercadona
06/12/2026,Cash,Pets,-30,GBP,-30,GBP,pienso
07/12/2026,Cash,Salary,1500,GBP,1500,GBP,
08/12/2026,Cash,Rarísima,-4,GBP,-4,GBP,
"""


def test_import_monefy_dedups_on_reimport():
    r = client.post("/api/import/monefy", json={"csv": CSV}, headers=h()).json()
    assert r == {"read": 5, "imported": 5, "skipped": 0}
    r = client.post("/api/import/monefy", json={"csv": CSV}, headers=h()).json()
    assert r == {"read": 5, "imported": 0, "skipped": 5}
    cats = sorted(t["category"] for t in client.get("/api/transactions", headers=h()).json()["transactions"])
    assert cats == ["eating_out", "groceries", "groceries", "horus", "salary"]


def test_tools_visibility_and_add():
    names = [t["name"] for t in client.get("/tools", headers=h()).json()["tools"]]
    assert {"get_month_summary", "list_transactions", "add_transaction"} <= set(names)
    assert client.get("/tools", headers=h(OTHER)).json()["tools"] == []
    assert client.post("/tools/get_month_summary", json={}, headers=h(OTHER)).status_code == 403

    r = client.post("/tools/add_transaction", headers=h(),
                    json={"type": "expense", "category": "Comer fuera", "amount": 23.4, "note": "cena"})
    assert r.status_code == 200, r.text
    s = client.post("/tools/get_month_summary", json={}, headers=h()).json()
    body = s.get("result", s)
    assert body["expense_cents"] == 2340 and body["expense"] == "23,40 €"


# --- Plan, apartados, deudas y dashboard -----------------------------------------------------

from app import planning  # noqa: E402


@pytest.fixture(autouse=True)
def clean_plan():
    for t in ("plan", "debt_payments", "debts", "goals"):
        fin.store._conn.execute(f"DELETE FROM {t}")
    fin.store._conn.commit()


def test_plan_keeps_history_and_house_comes_from_fixed():
    for body in [
        {"kind": "budget", "key": "groceries", "cents": 12000, "valid_from": "2026-01"},
        {"kind": "budget", "key": "groceries", "cents": 15000, "valid_from": "2026-07"},
        {"kind": "budget", "key": "house", "cents": 99900, "valid_from": "2026-01"},
        {"kind": "fixed", "key": "Alquiler", "cents": 48925, "valid_from": "2026-01"},
        {"kind": "fixed", "key": "Internet", "cents": 1350, "valid_from": "2026-01"},
        {"kind": "fixed", "key": "Internet", "cents": 0, "valid_from": "2026-09"},  # se da de baja
        {"kind": "target", "key": "investment", "cents": 40000, "valid_from": "2026-01"},
    ]:
        assert client.post("/api/plan", json=body, headers=h()).status_code == 200, body
    june, july, oct_ = (planning.plan_at(m) for m in ("2026-06", "2026-07", "2026-10"))
    assert june["budgets"]["groceries"] == 12000 and july["budgets"]["groceries"] == 15000
    assert june["budgets"]["house"] == 48925 + 1350          # fijos mandan sobre el presupuesto propio
    assert oct_["budgets"]["house"] == 48925 and oct_["fixed"] == {"Alquiler": 48925}
    assert june["targets"] == {"savings": 0, "investment": 40000}
    assert "2025-12" < "2026-01" and planning.plan_at("2025-12")["budgets"] == {}


@pytest.mark.parametrize("body", [
    {"kind": "budget", "key": "salary", "cents": 1},        # no es categoría de gasto
    {"kind": "target", "key": "coche", "cents": 1},
    {"kind": "fixed", "key": "", "cents": 1},
    {"kind": "otro", "key": "x", "cents": 1},
    {"kind": "budget", "key": "groceries", "cents": -1},
    {"kind": "budget", "key": "groceries", "cents": 1, "valid_from": "2026-13"},
])
def test_plan_validation(body):
    assert client.post("/api/plan", json=body, headers=h()).status_code == 422


def test_set_aside_counts_out_of_free_money():
    client.post("/api/transactions", json={"transactions": [
        txn(type="income", category="salary", cents=200000),
        txn(cents=50000),
        txn(type="set_aside", category="to_investment", cents=40000),
        txn(type="set_aside", category="to_savings", cents=30000),
    ]}, headers=h())
    s = client.get("/api/summary?month=2026-12", headers=h()).json()
    assert s["expense_cents"] == 50000 and s["set_aside_cents"] == 70000 and s["balance_cents"] == 80000
    assert client.post("/api/transactions", json={"transactions": [txn(type="set_aside", category="groceries")]},
                       headers=h()).status_code == 422


def test_debts_and_payments():
    d = client.post("/api/debts", json={"creditor": "Papá", "initial_cents": 1100000}, headers=h()).json()["debts"][0]
    client.post("/api/debts/payments", json={"debt_id": d["id"], "date": "2026-06-01", "cents": 100000}, headers=h())
    r = client.post("/api/debts/payments", json={"debt_id": d["id"], "date": "2026-07-01", "cents": 50000}, headers=h())
    debt = r.json()["debts"][0]
    assert debt["remaining_cents"] == 950000 and debt["progress"] == round(150000 / 1100000, 4)
    pid = debt["payments"][0]["id"]
    debt = client.post("/api/debts/payments/delete", json={"id": pid}, headers=h()).json()["debts"][0]
    assert debt["remaining_cents"] == 1000000
    assert client.post("/api/debts/payments", json={"debt_id": str(uuid.uuid4()), "date": "2026-06-01", "cents": 1},
                       headers=h()).status_code == 404
    assert client.post("/api/debts/delete", json={"id": d["id"]}, headers=h()).json()["debts"] == []


def test_goals_start_empty_and_save():
    assert client.get("/api/goals", headers=h()).json() == {"goals": []}
    g = client.post("/api/goals", json={"name": "Parapente", "price_cents": 120000}, headers=h()).json()["goals"]
    assert g[0]["name"] == "Parapente" and g[0]["linked_cents"] == 0


def test_dashboard():
    client.post("/api/plan", json={"kind": "budget", "key": "groceries", "cents": 20000, "valid_from": "2026-01"}, headers=h())
    client.post("/api/plan", json={"kind": "target", "key": "investment", "cents": 40000, "valid_from": "2026-01"}, headers=h())
    client.post("/api/transactions", json={"transactions": [
        txn(date="2026-10-03", cents=10000), txn(date="2026-11-03", cents=30000),
        txn(date="2026-12-03", cents=15000),
        txn(date="2026-12-01", type="income", category="salary", cents=200000),
        txn(date="2025-10-01", type="set_aside", category="to_investment", cents=150000),  # histórico
        txn(date="2026-12-01", type="set_aside", category="to_investment", cents=40000),
    ]}, headers=h())
    d = client.get("/api/dashboard?month=2026-12&months=6", headers=h()).json()
    assert d["current"] == {"month": "2026-12", "income": 200000, "expense": 15000, "savings": 0,
                            "investment": 40000, "free": 145000}
    g = next(r for r in d["by_category"] if r["category"] == "groceries")
    assert g == {"category": "groceries", "name": "Supermercado", "spent": 15000, "budget": 20000, "avg_6m": 20000}
    assert d["targets"]["investment"] == {"target": 40000, "actual": 40000}
    assert [s["month"] for s in d["series"]] == ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"]
    assert d["wealth_total"] == {"savings": 0, "investment": 190000}   # incluye lo anterior a la ventana
    assert d["wealth"][-1] == {"month": "2026-12", "savings": 0, "investment": 190000}


def test_migration_from_v0(tmp_path):
    import sqlite3

    from app.db import Store

    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript("""
    CREATE TABLE transactions (id TEXT PRIMARY KEY, date TEXT NOT NULL,
      type TEXT NOT NULL CHECK (type IN ('expense', 'income')), category TEXT NOT NULL,
      cents INTEGER NOT NULL CHECK (cents > 0), note TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT 'app',
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT);
    INSERT INTO transactions VALUES ('a', '2026-01-01', 'income', 'savings', 100, '', 'app', 'x', 'x', NULL);
    INSERT INTO transactions VALUES ('b', '2026-01-02', 'expense', 'groceries', 200, 'pan', 'app', 'x', 'x', 'borrado');
    """)
    conn.commit()
    conn.close()
    s = Store(path)
    assert [(t["id"], t["category"]) for t in s.list()] == [("a", "other_income")]
    s.upsert([{"id": str(uuid.uuid4()), "date": "2026-01-03", "type": "set_aside", "category": "to_savings", "cents": 5}])
    assert s.count() == 2
    assert Store(path).count() == 2     # reabrir no vuelve a migrar


def test_history_filters():
    client.post("/api/transactions", json={"transactions": [
        txn(date="2026-09-03", cents=1000),
        txn(date="2026-10-03", cents=2000), txn(date="2026-10-04", category="horus", cents=500),
        txn(date="2026-10-01", type="income", category="salary", cents=300000),
        txn(date="2026-11-01", type="set_aside", category="to_investment", cents=40000),
    ]}, headers=h())
    r = client.get("/api/history?from=2026-10&to=2026-12", headers=h()).json()
    assert r["months"] == ["2026-10", "2026-11", "2026-12"] and r["first_month"] == "2026-09"
    s = {x["key"]: x["cents"] for x in r["series"]}
    assert s == {"income": [300000, 0, 0], "expense": [2500, 0, 0], "investment": [0, 40000, 0], "savings": [0, 0, 0]}

    assert {x["key"]: x["before"] for x in r["series"]} == {"income": 0, "expense": 1000, "investment": 0, "savings": 0}
    r12 = client.get("/api/history?from=2026-12&to=2026-12", headers=h()).json()
    assert {x["key"]: x["before"] for x in r12["series"]}["investment"] == 40000

    r = client.get("/api/history?from=2026-09&to=2026-10&categories=groceries", headers=h()).json()
    assert {x["key"]: x["cents"] for x in r["series"]}["expense"] == [1000, 2000]

    r = client.get("/api/history?from=2026-09&to=2026-10&group=category&categories=groceries,horus", headers=h()).json()
    assert [(x["key"], x["name"], x["cents"], x["total"]) for x in r["series"]] == [
        ("groceries", "Supermercado", [1000, 2000], 3000), ("horus", "Horus", [0, 500], 500)]

    assert client.get("/api/history?group=category", headers=h()).status_code == 422
    assert client.get("/api/history?categories=nada", headers=h()).status_code == 422
    assert client.get("/api/history?from=2026-13", headers=h()).status_code == 422
    assert client.get("/api/history", headers=h(OTHER)).status_code == 403


def test_digest(monkeypatch):
    from datetime import date

    from app import finance as fin
    monkeypatch.setattr(fin, "today", lambda: date(2026, 12, 22))
    client.post("/api/plan", json={"kind": "budget", "key": "groceries", "cents": 10000, "valid_from": "2026-01"}, headers=h())
    client.post("/api/plan", json={"kind": "budget", "key": "eating_out", "cents": 9000, "valid_from": "2026-01"}, headers=h())
    client.post("/api/transactions", json={"transactions": [
        txn(date="2026-12-03", cents=12000), txn(date="2026-12-04", category="eating_out", cents=3000)]}, headers=h())
    d = client.get("/api/digest", headers=h()).json()
    assert d["text"].splitlines() == [
        "💶 Finanzas · diciembre (día 22 de 31)",
        "  Gastado 150 € de 190 € (79 %)",
        "  ⚠️ Se pasan: Supermercado (120 € de 100 €)",
    ]


def test_settings_validation_and_names():
    r = client.get("/api/settings", headers=h()).json()
    assert r["settings"]["budget_alerts"]["thresholds"] == [80, 100] and len(r["settings"]["categories"]["slots"]) == 14
    slots = r["settings"]["categories"]["slots"]
    hidden = [None if c == "horus" else c for c in slots]
    ok = client.post("/api/settings", headers=h(), json={
        "categories": {"names": {"eating_out": "Restaurantes", "groceries": "Supermercado"}, "slots": hidden},
        "log_reminder": {"days": 5, "time": "20:30"}, "budget_alerts": {"thresholds": [100, 90]}})
    assert ok.status_code == 200
    s = ok.json()["settings"]
    assert s["categories"]["names"] == {"eating_out": "Restaurantes"}      # igual que el de siempre = sin cambio
    assert s["budget_alerts"]["thresholds"] == [90, 100] and s["log_reminder"]["days"] == 5
    # El nombre nuevo se usa en todo el servicio y se acepta al apuntar desde el bot.
    from app import categories
    assert categories.resolve("restaurantes", "expense") == "eating_out"
    assert categories.resolve("Eating out", "expense") == "eating_out"
    for bad in ({"categories": {"slots": slots[:13]}}, {"categories": {"slots": ["groceries"] * 14}},
                {"categories": {"slots": [None] * 14}}, {"categories": {"names": {"nada": "x"}}},
                {"log_reminder": {"time": "9:00"}}, {"budget_alerts": {"thresholds": [5]}}, {"otro": {}}):
        assert client.post("/api/settings", headers=h(), json=bad).status_code == 422, bad


def test_budget_alerts_once_per_threshold(monkeypatch):
    from datetime import date

    from app import notify
    monkeypatch.setattr(fin, "today", lambda: date(2026, 12, 22))
    client.post("/api/plan", json={"kind": "budget", "key": "groceries", "cents": 10000, "valid_from": "2026-01"}, headers=h())
    client.post("/api/plan", json={"kind": "budget", "key": "eating_out", "cents": 100000, "valid_from": "2026-01"}, headers=h())
    sent = []
    fin.store.upsert([fin.validate(txn(date="2026-12-03", cents=8500))])
    assert notify.check_alerts({"2026-12"}, sent.append) == ["⚠️ Llevas el 85 % de Supermercado: 85 € de 100 €"]
    assert notify.check_alerts({"2026-12"}, sent.append) == []                 # ya avisado
    fin.store.upsert([fin.validate(txn(date="2026-12-04", cents=3000))])
    assert notify.check_alerts({"2026-12"}, sent.append) == ["🚨 Te has pasado de Supermercado: 115 € de 100 € (115 %)"]
    # Meses pasados no avisan; y desactivadas, nada.
    assert notify.check_alerts({"2026-11"}, sent.append) == []
    client.post("/api/settings", headers=h(), json={"budget_alerts": {"enabled": False}})
    fin.store.upsert([fin.validate(txn(date="2026-12-05", category="eating_out", cents=95000))])
    assert notify.check_alerts({"2026-12"}, sent.append) == []
    # Solo el total: 85 + 30 + 950 = 1.065 € de 1.100 €.
    client.post("/api/settings", headers=h(), json={"budget_alerts": {"enabled": True, "categories": False}})
    assert notify.check_alerts({"2026-12"}, sent.append) == ["⚠️ Llevas el 97 % del presupuesto total: 1.065 € de 1.100 €"]
    assert len(sent) == 3


def test_log_reminder(monkeypatch):
    from datetime import datetime

    from app import notify
    sent = []
    D = lambda s: datetime.strptime(s, "%Y-%m-%d %H:%M")  # noqa: E731
    assert notify.tick(D("2026-12-22 21:00"), sent.append) and "Aún no has apuntado" in sent[-1]
    assert not notify.tick(D("2026-12-22 22:00"), sent.append)                 # una vez al día
    fin.store.upsert([fin.validate(txn(date="2026-12-22", cents=500))])
    c = fin.store._conn
    c.execute("UPDATE transactions SET created_at = '2026-12-21T10:00:00+00:00'")
    c.commit()
    assert not notify.tick(D("2026-12-23 21:00"), sent.append)                 # 3 días aún no
    assert not notify.tick(D("2026-12-24 20:59"), sent.append)                 # aún no es la hora
    assert notify.tick(D("2026-12-24 21:00"), sent.append) and sent[-1].startswith("✍️ Llevas 3 días")
    client.post("/api/settings", headers=h(), json={"log_reminder": {"enabled": False}})
    assert not notify.tick(D("2026-12-25 21:00"), sent.append)


def test_export_monefy_roundtrip():
    from app import monefy
    client.post("/api/import/monefy", json={"csv": CSV}, headers=h())
    fin.store.upsert([fin.validate(txn(date="2026-12-09", type="set_aside", category="to_savings", cents=10000, note="hucha")),
                      fin.validate(txn(date="2026-12-10", category="vehicles", cents=135949, note="Taller, ruedas"))])
    r = client.get("/api/export/monefy", headers=h()).json()
    raw = r["csv"]
    assert "\r\n" in raw and not raw.endswith("\n") and not raw.startswith("\ufeff")
    lines = raw.split("\r\n")
    assert lines[0] == "date,account,category,amount,currency,converted amount,currency,description"
    assert lines[1] == "05/12/2026,Cash,Groceries,-12.5,GBP,-12.5,GBP,Mercadona"
    assert '07/12/2026,Cash,Salary,"1,500",GBP,"1,500",GBP,' in lines
    assert "09/12/2026,Cash,Savings,-100,GBP,-100,GBP,hucha" in lines
    assert lines[-1] == '10/12/2026,Cash,Vehículos,"-1,359.49",GBP,"-1,359.49",GBP,"Taller, ruedas"'
    assert r["count"] == 7 and r["filename"].endswith(".csv")
    # Lo exportado se vuelve a leer igual, también lo apartado.
    back = monefy.parse(raw)
    assert [(t["date"], t["type"], t["category"], t["cents"]) for t in back][-3:] == [
        ("2026-12-08", "expense", "eating_out", 400), ("2026-12-09", "set_aside", "to_savings", 10000),
        ("2026-12-10", "expense", "vehicles", 135949)]


def test_alerts_baseline_skips_what_was_already_reached(monkeypatch):
    from datetime import date

    from app import notify
    monkeypatch.setattr(fin, "today", lambda: date(2026, 12, 22))
    client.post("/api/plan", json={"kind": "budget", "key": "groceries", "cents": 10000, "valid_from": "2026-01"}, headers=h())
    fin.store.upsert([fin.validate(txn(date="2026-12-03", cents=9000))])
    assert notify.baseline() == 2 and notify.baseline() == 0      # 80 % de Supermercado y del total: no se avisan
    sent = []
    assert notify.check_alerts({"2026-12"}, sent.append) == []
    fin.store.upsert([fin.validate(txn(date="2026-12-04", cents=2000))])
    assert notify.check_alerts({"2026-12"}, sent.append) == ["🚨 Te has pasado de Supermercado: 110 € de 100 € (110 %)",
                                                             "🚨 Te has pasado del presupuesto total: 110 € de 100 € (110 %)"]


def _debt(**kw):
    body = {"id": str(uuid.uuid4()), "creditor": "Papá", "initial_cents": 100000, **kw}
    client.post("/api/debts", json=body, headers=h())
    return body["id"]


def _state(debt_id):
    d = next(d for d in client.get("/api/debts", headers=h()).json()["debts"] if d["id"] == debt_id)
    return d["paid_cents"], d["payments"]


def _save(t):
    assert client.post("/api/transactions", json={"transactions": [t]}, headers=h()).status_code == 200


def _linked(t):
    rows = client.get("/api/transactions", headers=h()).json()["transactions"]
    return next(r["debt_id"] for r in rows if r["id"] == t["id"])


def test_expense_linked_to_debt_keeps_both_in_step():
    a, b = _debt(), _debt(creditor="Banco")
    t = txn(cents=5000, note="cuota", debt_id=a)
    _save(t)
    _save(t)                                                            # reenvío: no duplica el pago
    assert _state(a)[0] == 5000 and _state(a)[1][0]["txn_id"] == t["id"] and _linked(t) == a
    # Un cliente sin actualizar no manda debt_id: el enlace sigue y el pago recoge el cambio.
    _save({**{k: v for k, v in t.items() if k != "debt_id"}, "cents": 7000, "date": "2026-12-09"})
    assert _state(a)[0] == 7000 and _state(a)[1][0]["date"] == "2026-12-09" and _linked(t) == a
    _save({**t, "debt_id": b})                                          # a otra deuda
    assert _state(a) == (0, []) and _state(b)[0] == 5000
    _save({**t, "debt_id": None})
    assert _state(b)[0] == 0 and _linked(t) is None
    _save(t)
    client.post("/api/transactions/delete", json={"ids": [t["id"]]}, headers=h())
    assert _state(a)[0] == 0


def test_linking_reuses_the_payment_written_by_hand():
    debt = _debt()
    pay = {"debt_id": debt, "date": "2026-12-03", "cents": 5000, "note": "a mano"}
    for _ in range(2):
        client.post("/api/debts/payments", json=pay, headers=h())
    client.post("/api/debts/payments", json={**pay, "date": "2026-11-01"}, headers=h())
    first, second, third = (txn(cents=5000, debt_id=debt) for _ in range(3))
    _save(first)
    _save(second)
    assert _state(debt)[0] == 15000 and sum(p["txn_id"] is not None for p in _state(debt)[1]) == 2
    _save(third)                                                        # el que queda es de hace un mes: es otro pago
    assert _state(debt)[0] == 20000
    _save({**first, "debt_id": None})                                   # vuelve a ser un pago suelto
    assert _state(debt)[0] == 20000 and sum(p["txn_id"] is None for p in _state(debt)[1]) == 2
    assert {p["note"] for p in _state(debt)[1]} == {"a mano", ""}


def test_debt_or_payment_deleted_leaves_the_expense_unlinked():
    debt = _debt()
    t = txn(debt_id=debt)
    _save(t)
    client.post("/api/debts/payments/delete", json={"id": _state(debt)[1][0]["id"]}, headers=h())
    assert _linked(t) is None
    _save(t)
    client.post("/api/debts/delete", json={"id": debt}, headers=h())
    assert _linked(t) is None
    _save(t)                                                            # llega tarde de un móvil sin conexión
    assert _linked(t) is None
    income = txn(type="income", category="salary", debt_id=_debt())
    _save(income)
    assert _linked(income) is None


def test_migration_from_v2_keeps_data(tmp_path):
    import sqlite3

    from app import db
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(db._TRANSACTIONS + db._OTHERS + """
        INSERT INTO debts VALUES ('d', 'Papá', 1000, '', 'x', NULL);
        INSERT INTO debt_payments VALUES ('p', 'd', '2026-12-01', 300, 'n', 'x', NULL);
        INSERT INTO transactions VALUES ('t', '2026-12-01', 'expense', 'home', 300, '', 'app', 'x', 'x', NULL);
        PRAGMA user_version = 2;""")
    old.close()
    for _ in range(2):                                                  # abrirla otra vez no falla
        s = db.Store(path)
        assert s.list()[0]["debt_id"] is None and s.debts()[0]["payments"][0]["txn_id"] is None
        s._conn.close()


def test_split_pending(monkeypatch):
    from datetime import datetime

    from app import notify
    D = lambda s: datetime.strptime(s, "%Y-%m-%d %H:%M")  # noqa: E731
    sent = []
    mark = lambda i: next(r["split_pending"] for r in fin.store.list() if r["id"] == i)  # noqa: E731
    assert not notify.split_tick(D("2026-12-23 10:00"), sent.append)            # primera vez: solo toma nota
    a = txn(date="2026-12-12", cents=123450, note="Casa rural", split_pending=True)
    b = txn(date="2026-12-20", cents=8420, note="", split_pending=True)
    _save(a)
    _save(b)
    assert mark(a["id"]) is True
    _save({k: v for k, v in a.items() if k != "split_pending"})                 # un cliente sin actualizar no la quita
    assert mark(a["id"]) is True
    assert not notify.split_tick(D("2026-12-27 19:59"), sent.append)            # el domingo a las 20:00
    def broken(text):
        raise RuntimeError
    with pytest.raises(RuntimeError):
        notify.split_tick(D("2026-12-27 20:00"), broken)
    assert notify.split_tick(D("2026-12-27 20:01"), sent.append)                # si falla, se reintenta
    assert not notify.split_tick(D("2026-12-28 20:00"), sent.append) and len(sent) == 1
    assert sent[0].startswith("⚖️ Tienes 2 gastos por repartir:\n  • Casa rural: 1.234,50 € (12/12)\n  • ")
    assert "84,20 € (20/12)" in sent[0]
    _save({**a, "split_pending": False})
    _save({**b, "split_pending": False})
    assert mark(a["id"]) is False
    assert not notify.split_tick(D("2027-01-03 20:00"), sent.append)            # nada pendiente
    _save({**a, "split_pending": True})
    assert not notify.split_tick(D("2027-01-04 09:00"), sent.append)            # marcar entre semana no lo dispara
    r = client.post("/api/settings", headers=h(), json={"split_reminder": {"weekday": 0, "time": "09:30"}})
    assert r.json()["settings"]["split_reminder"] == {"enabled": True, "weekday": 0, "time": "09:30"}
    assert client.post("/api/settings", headers=h(), json={"split_reminder": {"weekday": 7}}).status_code == 422


def test_migration_splits_fuel_and_retires_toiletry(tmp_path):
    import json
    import sqlite3

    from app.db import Store
    path = tmp_path / "v6.db"
    s = Store(path)
    notes = {"Gasolina": "fuel", "Gasofa": "fuel", "Gas": "fuel", "Bombona de gas": "vehicles", "Parking gasolinera": "vehicles", "GLP autopista": "fuel", "Gasóleo": "fuel", "Taller": "vehicles", "": "vehicles"}
    s.upsert([txn(category="vehicles", note=n) for n in notes] + [txn(category="toiletry", note="Gel"),
                                                                  txn(category="house", note="Gasoil")])
    for key, month, cents in (("health", "2026-01", 1000), ("health", "2026-05", 2000),
                              ("toiletry", "2026-03", 500), ("toiletry", "2026-06", 0)):
        s.set_plan("budget", key, cents, month)
    slots = ["clothes", "toiletry", None] + ["groceries"] * 11
    s.set_meta("settings", json.dumps({"categories": {"names": {"toiletry": "Aseo", "health": "Médico"}, "slots": slots}}))
    s._conn.execute("PRAGMA user_version = 6"); s._conn.commit(); s._conn.close()

    for _ in range(2):      # reabrir no vuelve a migrar
        s = Store(path)
        assert {t["note"]: t["category"] for t in s.list()} == {**notes, "Gel": "health", "Gasoil": "house"}
        assert {(r["key"], r["valid_from"]): r["cents"] for r in s.plan_rows("budget")} == {
            ("health", "2026-01"): 1000, ("health", "2026-03"): 1500, ("health", "2026-05"): 2500, ("health", "2026-06"): 2000}
        saved = json.loads(s.get_meta("settings"))["categories"]
        assert saved["names"] == {"health": "Médico"} and saved["slots"] == ["clothes", "fuel"] + slots[2:]
        s._conn.close()
    assert sqlite3.connect(path).execute("PRAGMA user_version").fetchone()[0] == 9


def test_migration_puts_fuel_in_an_empty_slot_if_toiletry_was_hidden(tmp_path):
    import json

    from app.db import Store
    path = tmp_path / "v6.db"
    s = Store(path)
    s.set_meta("settings", json.dumps({"categories": {"slots": ["clothes", None, None]}}))
    s._conn.execute("PRAGMA user_version = 6"); s._conn.commit(); s._conn.close()
    assert json.loads(Store(path).get_meta("settings"))["categories"]["slots"] == ["clothes", "fuel", None]


def test_fuel_names_and_retired_category():
    from app import categories, monefy
    assert [categories.resolve(x, "expense") for x in ("gasolina", "GLP", "Higiene")] == ["fuel", "fuel", "health"]
    # Un móvil que estaba sin conexión con la app anterior: el gasto no se pierde.
    client.post("/api/transactions", json={"transactions": [txn(category="toiletry")]}, headers=h()).raise_for_status()
    assert fin.store.list()[0]["category"] == "health"
    csv = "date,account,category,amount,currency,converted amount,currency,description\n"
    rows = "01/02/2026,Cash,Car,-20,GBP,-20,GBP,Gasolina\n01/02/2026,Cash,Car,-20,GBP,-20,GBP,Taller"
    assert [t["category"] for t in monefy.parse(csv + rows)] == ["fuel", "vehicles"]


def test_savings_linked_to_bucket_list():
    def goal(name="Kayak"):
        gid = str(uuid.uuid4())
        client.post("/api/goals", json={"id": gid, "name": name, "price_cents": 20000}, headers=h())
        return gid

    def state(gid):
        g = next(g for g in client.get("/api/goals", headers=h()).json()["goals"] if g["id"] == gid)
        return g["linked_cents"]

    def link(t):
        return next(r["goal_id"] for r in client.get("/api/transactions", headers=h()).json()["transactions"] if r["id"] == t["id"])

    a, b = goal(), goal("Tienda")
    t = txn(type="set_aside", category="to_savings", cents=5000, goal_id=a)
    _save(t)
    _save(t)                                                            # reenvío: no suma dos veces
    assert state(a) == 5000 and state(b) == 0
    _save({**{k: v for k, v in t.items() if k != "goal_id"}, "cents": 7000})    # cliente sin actualizar
    assert state(a) == 7000
    client.post("/api/goals", json={"id": a, "name": "Kayak", "price_cents": 30000, "saved_cents": 2000}, headers=h())
    assert state(a) == 7000                                             # una app sin actualizar aún lo manda: se ignora
    _save({**t, "goal_id": b})
    assert state(a) == 0 and state(b) == 5000
    _save({**t, "goal_id": None})
    assert state(b) == 0
    _save(t)
    _save({**t, "category": "to_investment"})                           # la inversión no suma
    assert state(a) == 0 and link(t) is None
    _save(t)
    client.post("/api/transactions/delete", json={"ids": [t["id"]]}, headers=h())
    assert state(a) == 0
    t = txn(type="set_aside", category="to_savings", goal_id=a)
    _save(t)
    client.post("/api/goals/delete", json={"id": a}, headers=h())
    assert link(t) is None
    _save(t)                                                            # llega tarde de un móvil sin conexión
    assert link(t) is None
    e = txn(goal_id=b)
    _save(e)
    assert link(e) is None


def test_migration_to_v9_drops_manual_savings(tmp_path):
    import sqlite3

    from app import db
    path = tmp_path / "v8.db"
    s = db.Store(path)
    s._conn.executescript("""ALTER TABLE goals ADD COLUMN saved_cents INTEGER NOT NULL DEFAULT 0 CHECK (saved_cents >= 0);
        INSERT INTO goals (id, name, price_cents, done, created_at) VALUES ('g', 'Kayak', 20000, 0, 'x');
        INSERT INTO transactions (id, date, type, category, cents, created_at, updated_at, goal_id)
            VALUES ('t', '2026-12-01', 'set_aside', 'to_savings', 500, 'x', 'x', 'g');
        PRAGMA user_version = 8;""")
    s._conn.close()
    for _ in range(2):
        s = db.Store(path)
        assert s.goals() == [{"id": "g", "name": "Kayak", "price_cents": 20000, "done": 0, "linked_cents": 500}]
        s._conn.close()
    assert "saved_cents" not in [r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(goals)")]
