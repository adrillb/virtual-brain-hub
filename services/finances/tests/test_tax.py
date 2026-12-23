"""Motor del IRPF, con cifras inventadas. Los casos base usan la escala gallega anterior a la rebaja
(son los del diseño, calculados aparte)."""

import pytest

from app import tax, tax_rules

OLD_GALICIA = [(0, .09), (12985.35, .1165), (21068.60, .149), (35200, .184), (60000, .225)]


def rules_of(year, region="galicia"):
    return tax_rules.for_year(year, region)[0]


def before_cut(year):
    return {**rules_of(year), "region": OLD_GALICIA}


@pytest.mark.parametrize("year,gross,ss,base,due,rate", [
    (2026, 16000, 1040, 5847, 0, 0),
    (2026, 18500, 1202.5, 12275.12, 912.95, 5.23),
    (2026, 30000, 1950, 26050, 4794.60, 16.42),
    (2026, 42000, 2730, 37270, 8294.28, 20.08),
    (2027, 20000, 1304, 15497.29, 1327.11, 7.03),
    (2027, 42000, 2738.4, 37261.6, 8291.18, 20.08),
])
def test_design_cases(year, gross, ss, base, due, rate):
    r = tax.income_tax(before_cut(year), gross, ss)
    assert r["base"] == pytest.approx(base, abs=.01)
    assert r["tax"] == pytest.approx(due, abs=.01)
    assert tax.withholding_rate(before_cut(year), gross, ss) == rate


def test_galicia_cut_lowers_a_quarter_point_up_to_60000():
    new, old = (tax.income_tax(r, 30000, 1950)["tax"] for r in (rules_of(2026), before_cut(2026)))
    assert old - new == pytest.approx((26050 - 5789) * .0025, abs=.01)
    new, old = (tax.income_tax(r, 90000, 4000)["tax"] for r in (rules_of(2026), before_cut(2026)))
    assert old - new == pytest.approx((60000 - 5789) * .0025, abs=.01)


def test_catalonia():
    """Base 26.050 €: 1.187,50 + 1.187,50 + 4.050 al 16 %, menos el mínimo de 5.550 € al 9,5 %."""
    r = tax.income_tax(rules_of(2026, "catalonia"), 30000, 1950)
    assert r["region"] == pytest.approx(2375 + 648 - 527.25)
    assert r["state"] == tax.income_tax(rules_of(2026), 30000, 1950)["state"]


def test_balearics_and_madrid():
    """La misma base de 26.050 €."""
    r = tax.income_tax(rules_of(2026, "balearics"), 30000, 1950)
    assert r["region"] == pytest.approx(1800 + 8050 * .1425 - 5550 * .09)
    r = tax.income_tax(rules_of(2026, "madrid"), 30000, 1950)
    assert r["region"] == pytest.approx(1739.53 + 7045.37 * .128 - 5956.65 * .085, abs=.01)


def test_past_years():
    """2022: neto 15.000 €, reducción 5.565 − 1,5 × 1.885 = 2.737,50; base 10.262,50. 2023, Baleares: neto 20.000 €, sin
    reducción; base 18.000. 2025, Cataluña: la misma escala que en 2026."""
    r = tax.income_tax(rules_of(2022, "madrid"), 16000, 1000)
    assert r["base"] == pytest.approx(10262.5) and r["low_wage"] == 0
    assert r["tax"] == pytest.approx((10262.5 - 5550) * .095 + (10262.5 - 5777.55) * .085)
    r = tax.income_tax(rules_of(2023, "balearics"), 21400, 1400)
    assert r["region"] == pytest.approx(950 + 8000 * .1175 - 5550 * .095)
    assert tax.work_reduction(15000, rules_of(2023)) == pytest.approx(6498 - 1.14 * 952.5)
    assert rules_of(2025, "catalonia")["region"] == rules_of(2026, "catalonia")["region"]
    assert rules_of(2024, "catalonia")["region"][0][1] == .105
    assert rules_of(2025)["region"] == OLD_GALICIA and not rules_of(2025)["region_note"] and rules_of(2027)["region_note"]
    assert tax.income_tax(rules_of(2023), 30000, 1950, donations=200)["donations"] == pytest.approx(150 * .8 + 50 * .35)


@pytest.mark.parametrize("region", tax_rules.REGIONS)
@pytest.mark.parametrize("year", tax_rules.YEARS)
def test_scales_are_well_formed(year, region):
    rules = rules_of(year, region)
    for name in ("state", "region", "savings"):
        starts, rates = zip(*rules[name])
        assert starts[0] == 0 and list(starts) == sorted(set(starts)) and list(rates) == sorted(rates)


def test_two_payers():
    rules = before_cut(2026)
    due = tax.income_tax(rules, 27000, 1755)["tax"]
    assert due == pytest.approx(3955.90, abs=.01) and due - 1050 == pytest.approx(2905.90, abs=.01)
    assert tax.must_declare(rules, [12000, 15000])
    assert not tax.must_declare(rules, [18000, 1400])       # el segundo pagador no llega a 1.500 €
    assert not tax.must_declare(rules, [21000]) and tax.must_declare(rules, [22001])
    assert tax.must_declare(rules, [15000], other=1200)     # un alquiler, por ejemplo


def test_personal_situation():
    rules = rules_of(2026)
    plain = tax.income_tax(rules, 30000, 1950)
    assert tax.income_tax(rules, 30000, 1950, children=2)["tax"] < plain["tax"]
    # El plan de pensiones resta como mucho 1.500 €, al tipo marginal de ese tramo.
    assert plain["tax"] - tax.income_tax(rules, 30000, 1950, pension=5000)["tax"] == pytest.approx(1500 * plain["marginal"])
    assert plain["tax"] - tax.income_tax(rules, 30000, 1950, donations=350)["tax"] == pytest.approx(240)
    assert tax.income_tax(rules, 30000, 1950, savings=7000)["savings_tax"] == pytest.approx(1350)
    assert tax.income_tax(rules, 30000, 1950, deductions=99999)["tax"] == 0
    # Con más de 6.500 € de otras rentas se pierde la reducción por trabajo.
    assert tax.income_tax(rules, 16000, 1040, other=7000)["reduction"] == 0
    assert tax.income_tax(rules, 0, 0)["tax"] == 0


def test_social_security():
    rules = rules_of(2026)
    assert tax.social_security(rules, 2000) == pytest.approx(130)
    assert tax.social_security(rules, 2000, .5) == pytest.approx(65)
    assert tax.social_security(rules, 5201.20) == pytest.approx(5101.20 * .065 + 100 * .0019)
    assert tax.social_security(rules, 6000) == pytest.approx(5101.20 * .065 + 510.12 * .0019 + 388.68 * .0021)


def test_year_without_rules_uses_the_last_one():
    assert tax_rules.for_year(2031)[1] == 2027 and tax_rules.for_year(2026)[1] == 2026
    assert tax_rules.for_year(2024)[1] == 2024 and tax_rules.for_year(2020)[1] == 2022
