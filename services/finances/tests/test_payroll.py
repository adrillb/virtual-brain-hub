"""Nóminas, enlace con los ingresos y previsión. Cifras y empresas inventadas."""

import json
import sqlite3
import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import finance as fin
from app import import_payslips
from app.db import Store
from app.main import app

client = TestClient(app)
H = {"X-Internal-Token": "test-token", "X-User-Id": "1"}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for t in ("transactions", "payslips", "salaries", "tax_years"):
        fin.store._conn.execute(f"DELETE FROM {t}")
    fin.store._conn.commit()
    monkeypatch.setattr(fin, "today", lambda: date(2026, 7, 15))


def post(path, body, code=200):
    r = client.post(f"/api/{path}", json=body, headers=H)
    assert r.status_code == code, r.text
    return r.json()


def view(year=2026):
    return client.get(f"/api/payroll?year={year}", headers=H).json()


def slip(**kw):
    return {"id": str(uuid.uuid4()), "date": "2026-06-26", "kind": "month", "payer": "Acme", "gross_cents": 250000,
            "ss_cents": 16250, "irpf_cents": 40000, "received_cents": 190000, **kw}


def income(cents=190000, day="2026-06-26"):
    t = {"id": str(uuid.uuid4()), "date": day, "type": "income", "category": "salary", "cents": cents, "note": ""}
    post("transactions", {"transactions": [t]})
    return t


def incomes():
    return fin.store.list(category="salary")


def test_create_income_is_idempotent_and_uses_what_was_received():
    p = slip(create_income=True)            # neto 1.937,50 €, pero 37,50 € se fueron con la tarjeta de empleado
    post("payslips", p)
    post("payslips", p)
    assert [t["cents"] for t in incomes()] == [190000]
    row = view()["payslips"]
    assert len(row) == 1 and row[0]["net_cents"] == 193750 and row[0]["transaction_id"] == incomes()[0]["id"]


def test_linking_does_not_touch_the_income_and_later_edits_do():
    t = income()
    p = slip(transaction_id=t["id"])
    post("payslips", p)
    assert len(incomes()) == 1 and incomes()[0]["cents"] == 190000
    post("payslips", {**p, "received_cents": 185000, "date": "2026-06-27"})
    assert (incomes()[0]["cents"], incomes()[0]["date"]) == (185000, "2026-06-27")
    # Y al revés: corregir el ingreso cambia lo recibido, no el bruto.
    post("transactions", {"transactions": [{**t, "cents": 186000}]})
    row = view()["payslips"][0]
    assert (row["received_cents"], row["gross_cents"]) == (186000, 250000)


def test_one_income_for_the_last_payslip_and_the_settlement():
    t = income(250000)
    a = slip(transaction_id=t["id"])
    post("payslips", a)
    assert view()["mismatches"][0]["income_cents"] == 250000
    # Mientras no cuadra, corregir la nómina no toca el ingreso.
    post("payslips", {**a, "received_cents": 180000})
    assert incomes()[0]["cents"] == 250000
    m = client.get("/api/payslips/match?date=2026-06-26", headers=H).json()["incomes"]
    assert m[0]["linked_cents"] == 180000
    b = slip(kind="settlement", received_cents=70000, transaction_id=t["id"])
    post("payslips", b)
    assert view()["mismatches"] == []
    # Borrar una no borra el ingreso que comparten, aunque se pida.
    post("payslips/delete", {"id": b["id"], "delete_income": True})
    assert len(incomes()) == 1


def test_deleting_each_side():
    p = slip(create_income=True)
    post("payslips", p)
    post("transactions/delete", {"ids": [incomes()[0]["id"]]})
    assert view()["payslips"][0]["transaction_id"] is None
    q = slip(date="2026-05-29", create_income=True)
    post("payslips", q)
    post("payslips/delete", {"id": q["id"], "delete_income": True})
    assert incomes() == [] and len(view()["payslips"]) == 1
    post("payslips", q)                     # reenvío tardío: sigue borrada
    assert len(view()["payslips"]) == 1 and incomes() == []


@pytest.mark.parametrize("bad", [
    {"kind": "x"}, {"payer": " "}, {"gross_cents": 0}, {"irpf_cents": 250000}, {"date": "26/06/2026"},
    {"received_cents": -1}, {"transaction_id": str(uuid.uuid4())}, {"received_cents": 0, "create_income": True},
])
def test_payslip_validation(bad):
    post("payslips", slip(**bad), 422)


def test_forecast_uses_salary_and_last_rate():
    post("salaries", {"valid_from": "2026-01-01", "payer": "Acme", "annual_cents": 3000000, "payments": 12})
    for m in range(1, 7):
        post("payslips", slip(date=f"2026-{m:02d}-26"))
    c = view()["current"]
    assert c["gross_cents"] == 3000000 and c["ss_cents"] == 195000 and c["missing"] == []
    assert c["withheld_cents"] == 480000 and c["rate"] == 16
    assert c["result_cents"] == c["tax_cents"] - 480000
    # Manteniendo ese % lo que queda de año, la renta sale a cero.
    assert 240000 + 1500000 * c["keep_rate"] / 100 == pytest.approx(c["tax_cents"], abs=2)
    post("tax-years", {"year": 2026, "data": {"irpf_pct": 20}})
    assert view()["current"]["withheld_cents"] == 240000 + 300000


def test_missing_months_and_zero_withholding():
    post("salaries", {"valid_from": "2026-04-01", "payer": "Acme", "annual_cents": 3000000, "payments": 12})
    post("payslips", slip(date="2026-05-29", irpf_cents=0))
    assert view()["current"]["missing"] == ["2026-04", "2026-06"]       # mayo, sin retención, sí está apuntada


def test_job_change_by_days_and_first_extra():
    """Sueldo de 14 pagas empezado un 16 de agosto: 16 días de agosto y 136 de los 180 de la extra."""
    post("salaries", {"valid_from": "2026-08-16", "payer": "Beta", "annual_cents": 4200000, "payments": 14})
    months = {m["month"][5:]: m["expected"] for m in view()["current"]["months"]}
    assert months["07"] is None
    assert months["08"]["gross_cents"] == 160000 and months["09"]["gross_cents"] == 300000
    assert months["12"]["gross_cents"] == 300000 + round(300000 * 136 / 180)
    assert months["09"]["ss_cents"] == 22750        # 3.500 € al mes con las extras repartidas
    assert view(2027)["current"]["gross_cents"] == 4200000
    # Sin trabajo desde un día: se paga hasta la víspera.
    post("salaries", {"valid_from": "2026-10-11", "payer": "", "annual_cents": 0, "payments": 12})
    months = {m["month"][5:]: m["expected"] for m in view()["current"]["months"]}
    assert months["10"]["gross_cents"] == 100000 and months["11"] is None


def _result(due_minus_withheld):
    """Año cerrado con un resultado exacto: se ajusta lo ya retenido por otras rentas."""
    due = view()["current"]["tax_cents"]
    post("tax-years", {"year": 2026, "data": {"other_withheld_cents": due - 40000 - due_minus_withheld}})
    return view()["current"]


def test_status_margins():
    post("payslips", slip(gross_cents=3000000, ss_cents=195000))
    assert [_result(x)["status"] for x in (10100, 10000, 0, -10000, -10100)] == ["below", "even", "even", "even", "above"]
    assert _result(10100)["keep_rate"] is None          # ya no quedan nóminas: no se propone ningún %


def test_two_payers_must_declare():
    post("payslips", slip(gross_cents=1200000, ss_cents=78000, irpf_cents=0))
    assert not view()["current"]["must_declare"]
    post("payslips", slip(payer="Beta", gross_cents=1500000, ss_cents=97500, irpf_cents=105000))
    c = view()["current"]
    assert c["must_declare"] and c["payers"] == 2


def test_region_of_each_year():
    post("payslips", slip(gross_cents=3000000, ss_cents=195000))
    galicia = view()["current"]
    assert galicia["region_name"] == "Galicia" and galicia["notes"]
    post("tax-years", {"year": 2026, "data": {"region": "catalonia"}})
    c = view()["current"]
    assert c["region_name"] == "Cataluña" and c["notes"] == [] and c["tax_cents"] > galicia["tax_cents"]
    assert view(2027)["current"]["region_name"] == "Galicia"        # cada año lleva la suya
    post("tax-years", {"year": 2026, "data": {"region": "x"}}, 422)


def test_employee_card_only_where_the_company_has_it():
    post("salaries", {"valid_from": "2026-01-01", "payer": "Beta", "annual_cents": 3000000, "payments": 12, "card": True})
    post("payslips", slip(payer="Acme"))
    post("payslips", slip(payer="Beta", kind="other"))
    v = view()
    assert v["card_payers"] == ["Beta"] and {p["payer"]: p["card"] for p in v["payslips"]} == {"Acme": False, "Beta": True}


def test_past_year_uses_its_own_figures_and_lists_income_without_payslip():
    t = income(115000, "2024-03-28")
    post("payslips", slip(date="2024-06-28", gross_cents=3000000, ss_cents=195000, irpf_cents=400000))
    v = view(2024)
    c = v["current"]
    assert c["past"] and c["estimated"] and c["rules_year"] == 2024 and c["notes"] == []
    assert v["unlinked"] == [{"date": t["date"], "cents": 115000}] and view()["unlinked"] == []
    assert view()["current"]["past"] is False


def test_old_years_are_not_estimated():
    post("payslips", slip(date="2021-06-28"))
    assert view(2021)["current"]["estimated"] is False and view(2021)["current"]["gross_cents"] == 250000
    assert {y["year"]: y["estimated"] for y in view()["years"]} == {2021: False, 2026: True}
    assert view(2030)["current"]["estimated"] is True


def test_tax_year_validation():
    post("tax-years", {"year": 2026, "data": {"children": 1}})
    post("tax-years", {"year": 2026, "data": {"donations_cents": 10000}})
    assert view()["personal"]["children"] == 1 and view()["personal"]["donations_cents"] == 10000
    for bad in ({"children": -1}, {"irpf_pct": 90}, {"x": 1}, {"pension_cents": -5}):
        post("tax-years", {"year": 2026, "data": bad}, 422)
    post("salaries", {"valid_from": "2026-01-01", "payer": "A", "annual_cents": 100, "payments": 13}, 422)


def test_import_links_and_repeats(tmp_path, capsys):
    income(190000, "2026-05-29"); income(185000, "2026-06-26")
    data = {"payslips": [slip(date="2026-05-29"), slip(date="2026-06-26"), slip(date="2026-04-24")],
            "salaries": [{"valid_from": "2026-01-01", "payer": "Acme", "annual_cents": 3000000, "payments": 12}]}
    for p in data["payslips"]:
        p.pop("id")
    f = tmp_path / "d.json"
    f.write_text(json.dumps(data))
    import_payslips.main(str(f)); import_payslips.main(str(f))
    assert [bool(p["transaction_id"]) for p in view()["payslips"]] == [False, True, True]
    assert len(incomes()) == 2 and len(view()["salaries"]) == 1
    assert "sin ingreso" in capsys.readouterr().out


def test_migration_from_v3_keeps_data(tmp_path):
    path = tmp_path / "v3.db"
    s = Store(path)
    s.upsert([{"id": "a", "date": "2026-01-30", "type": "income", "category": "salary", "cents": 5, "note": ""}])
    for t in ("payslips", "salaries", "tax_years"):
        s._conn.execute(f"DROP TABLE {t}")
    s._conn.execute("PRAGMA user_version = 3"); s._conn.commit(); s._conn.close()
    s = Store(path)
    assert s.count() == 1 and s.payslips() == []
    assert sqlite3.connect(path).execute("PRAGMA user_version").fetchone()[0] == 5
