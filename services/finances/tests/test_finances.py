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
