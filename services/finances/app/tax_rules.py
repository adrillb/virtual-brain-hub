"""Cifras fiscales por año: solo datos, sin cálculos (están en tax.py). Importes en euros.

Declaración individual. La comunidad es la de cada año (donde se vivió más días). Cada enero: añadir el año con la
fuente de cada cifra y un caso de prueba. Un año futuro sin cifras usa las del último cargado, y la pantalla lo avisa.

Fuentes: 2022 a 2025, manuales prácticos de Renta de la AEAT (capítulos 1, 3, 14, 15 y 18). Desde 2026: Ley 35/2006
(escalas, mínimos y reducción por trabajo); RDL 5/2026 y RDL 38/2026 (deducción por salarios bajos de 2026 y 2027);
la escala de Galicia, con la rebaja de 0,25 puntos de su ley de medidas fiscales para 2027 (con efectos desde
1/1/2026); las de Cataluña, Baleares y Madrid no cambian en 2026 («Tributación autonómica. Medidas 2026», Hacienda).
"""

STATE = [(0, .095), (12450, .12), (20200, .15), (35200, .185), (60000, .225), (300000, .245)]

_CHILDREN = [2400, 2700, 4000, 4500]        # mínimo estatal por hijo: 1.º, 2.º, 3.º y desde el 4.º

# De cada comunidad, qué cambia y desde qué año: escala, mínimo personal y mínimos por hijo.
REGIONS = {
    "galicia": {"name": "Galicia", 2022: {
        "region": [(0, .09), (12985.35, .1165), (21068.60, .149), (35200, .184), (60000, .225)],
        "min_region": 5789, "children_region": [2503, 2816, 4172, 4694]}, 2026: {
        "region": [(0, .0875), (12985.35, .114), (21068.60, .1465), (35200, .1815), (60000, .225)],
        "region_note": "Incluye la rebaja del IRPF gallego aprobada en diciembre de 2026. Falta confirmarla en el DOG."}},
    # Usa los mínimos estatales.
    "catalonia": {"name": "Cataluña", 2022: {
        "region": [(0, .105), (12450, .12), (17707.20, .14), (21000, .15), (33007.20, .188), (53407.20, .215),
                   (90000, .235), (120000, .245), (175000, .255)],
        "min_region": 5550, "children_region": _CHILDREN}, 2025: {
        "region": [(0, .095), (12500, .125), (22000, .16), (33000, .19), (53000, .215), (90000, .235), (120000, .245),
                   (175000, .255)]}},
    # Sube el mínimo personal solo a partir de 65 años.
    "balearics": {"name": "Baleares", 2022: {
        "region": [(0, .095), (10000, .1175), (18000, .1475), (30000, .1775), (48000, .1925), (70000, .22), (90000, .23),
                   (120000, .24), (175000, .25)],
        "min_region": 5550, "children_region": [2400, 2700, 4400, 4950]}, 2023: {
        "children_region": [2400, 2970, 4400, 4950]}, 2024: {
        "region": [(0, .09), (10000, .1125), (18000, .1425), (30000, .175), (48000, .19), (70000, .2175), (90000, .2275),
                   (120000, .2375), (175000, .2475)]}},
    "madrid": {"name": "Madrid", 2022: {
        "region": [(0, .085), (12960.45, .107), (18433.20, .128), (34360.50, .174), (55596.90, .205)],
        "min_region": 5777.55, "children_region": [2498.40, 2810.70, 4400, 4950]}, 2023: {
        "region": [(0, .085), (13362.22, .107), (19004.63, .128), (35425.68, .174), (57320.40, .205)],
        "min_region": 5956.65, "children_region": [2575.85, 2897.83, 4400, 4950]}},
}

_BASE = {
    "state": STATE,
    "min_state": 5550,
    "children_state": _CHILDREN,
    "work_expenses": 2000,
    "pension_max": 1500,
    "work_reduction_other_max": 6500,       # con más de esto en otras rentas no hay reducción
    "declare_limit": 22000,
    "declare_second_payer": 1500,
    "low_wage_max": 0, "low_wage_from": 0,  # deducción por salarios bajos: existe desde 2025
    "solidarity": [],
    "note": "",
}

# Desde 2024. Reducción por rendimientos del trabajo: (hasta, importe al empezar el tramo, pendiente, inicio).
# Donativos: (primer tramo, % de ese tramo, % del resto).
_FROM_2024 = {
    **_BASE,
    "work_reduction": [(14852, 7302, 0, 0), (17673.52, 7302, 1.75, 14852), (19747.5, 2364.34, 1.14, 17673.52)],
    "declare_limit_payers": 15876,
    "donations": (250, .80, .40),
}
_SAVINGS_2023 = [(0, .19), (6000, .21), (50000, .23), (200000, .27), (300000, .28)]
_SAVINGS_2025 = [(0, .19), (6000, .21), (50000, .23), (200000, .27), (300000, .30)]

YEARS = {
    2022: {
        **_BASE,
        "savings": [(0, .19), (6000, .21), (50000, .23), (200000, .26)],
        "work_reduction": [(13115, 5565, 0, 0), (16825, 5565, 1.5, 13115)],
        "declare_limit_payers": 14000,
        "donations": (150, .80, .35),
        "ss_rate": .0635, "ss_max_base": 4139.40,
    },
    2023: {
        **_BASE,
        "savings": _SAVINGS_2023,
        "work_reduction": [(14047.5, 6498, 0, 0), (19747.5, 6498, 1.14, 14047.5)],
        "declare_limit_payers": 15000,
        "donations": (150, .80, .35),
        "ss_rate": .0645, "ss_max_base": 4495.50,
    },
    2024: {**_FROM_2024, "savings": _SAVINGS_2023, "ss_rate": .0647, "ss_max_base": 4720.50},
    2025: {
        **_FROM_2024,
        "savings": _SAVINGS_2025,
        "low_wage_max": 340, "low_wage_from": 16576,
        "ss_rate": .0648, "ss_max_base": 4909.50,
        # Cuota de solidaridad del trabajador: (desde qué parte por encima de la base máxima, tipo).
        "solidarity": [(0, .0015), (.10, .0017), (.50, .0019)],
    },
    2026: {
        **_FROM_2024,
        "savings": _SAVINGS_2025,
        "low_wage_max": 590.89, "low_wage_from": 17094,
        "ss_rate": .0650, "ss_max_base": 5101.20,
        "solidarity": [(0, .0019), (.10, .0021), (.50, .0024)],
    },
    2027: {
        **_FROM_2024,
        "savings": _SAVINGS_2025,
        "low_wage_max": 1033.58, "low_wage_from": 18004,
        "ss_rate": .0652, "ss_max_base": 5341.20,
        "solidarity": [(0, .0023), (.10, .0025), (.50, .0029)],
        "note": "La base máxima de cotización de 2027 es provisional.",
    },
}


def for_year(year: int, region: str = "galicia") -> tuple[dict, int]:
    """Las cifras de un año y una comunidad, y de qué año son (el último cargado que no lo supere, o el primero)."""
    known = max((y for y in YEARS if y <= year), default=min(YEARS))
    rules = {**YEARS[known], "region_name": REGIONS[region]["name"], "region_note": ""}
    for since, changes in REGIONS[region].items():
        if since != "name" and since <= known:
            rules.update(changes)
    return rules, known
