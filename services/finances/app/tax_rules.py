"""Cifras fiscales por año: solo datos, sin cálculos (están en tax.py). Importes en euros.

Declaración individual. La comunidad es la de cada año (donde se vivió más días). Cada enero: añadir el año con la fuente de cada cifra y un
caso de prueba. Un año sin cifras usa las del último cargado, y la pantalla lo avisa.

Fuentes: Ley 35/2006 (escalas, mínimos y reducción por trabajo); RDL 5/2026 y RDL 38/2026 (deducción por
salarios bajos de 2026 y 2027); Decreto Legislativo 1/2011 de Galicia (escala y mínimos autonómicos), con la
rebaja de 0,25 puntos de la ley de medidas fiscales de Galicia para 2027 (con efectos desde 1/1/2026);
Decreto Legislativo 1/2024 de Cataluña, art. 611-1, con la escala del Decreto-ley 5/2025;
Decreto Legislativo 1/2014 de Illes Balears y Decreto Legislativo 1/2010 de Madrid (manual de la Renta 2025 de la
AEAT; sin cambios de escala en 2026 según «Tributación autonómica. Medidas 2026», de Hacienda).
"""

STATE = [(0, .095), (12450, .12), (20200, .15), (35200, .185), (60000, .225), (300000, .245)]
GALICIA = [(0, .0875), (12985.35, .114), (21068.60, .1465), (35200, .1815), (60000, .225)]
CATALONIA = [(0, .095), (12500, .125), (22000, .16), (33000, .19), (53000, .215), (90000, .235), (120000, .245),
             (175000, .255)]
BALEARICS = [(0, .09), (10000, .1125), (18000, .1425), (30000, .175), (48000, .19), (70000, .2175), (90000, .2275),
             (120000, .2375), (175000, .2475)]
MADRID = [(0, .085), (13362.22, .107), (19004.63, .128), (35425.68, .174), (57320.40, .205)]
SAVINGS = [(0, .19), (6000, .21), (50000, .23), (200000, .27), (300000, .30)]

_CHILDREN = [2400, 2700, 4000, 4500]        # mínimo estatal por hijo: 1.º, 2.º, 3.º y desde el 4.º

# Escala, mínimo personal y mínimos por hijo de cada comunidad. Cataluña usa los mínimos estatales.
# Baleares sube el mínimo personal solo a partir de 65 años, y el de los hijos desde el segundo.
REGIONS = {
    "galicia": {"region_name": "Galicia", "region": GALICIA, "min_region": 5789, "children_region": [2503, 2816, 4172, 4694],
                "region_note": "Incluye la rebaja del IRPF gallego aprobada en diciembre de 2026. Falta confirmarla en el DOG."},
    "catalonia": {"region_name": "Cataluña", "region": CATALONIA, "min_region": 5550, "children_region": _CHILDREN,
                  "region_note": ""},
    "balearics": {"region_name": "Baleares", "region": BALEARICS, "min_region": 5550,
                  "children_region": [2400, 2970, 4400, 4950], "region_note": ""},
    "madrid": {"region_name": "Madrid", "region": MADRID, "min_region": 5956.65,
               "children_region": [2575.85, 2897.83, 4400, 4950], "region_note": ""},
}

_COMMON = {
    "state": STATE,
    "savings": SAVINGS,
    "min_state": 5550,
    "children_state": _CHILDREN,
    "work_expenses": 2000,
    "pension_max": 1500,
    # Reducción por rendimientos del trabajo: (hasta, importe al empezar el tramo, pendiente, inicio).
    "work_reduction": [(14852, 7302, 0, 0), (17673.52, 7302, 1.75, 14852), (19747.5, 2364.34, 1.14, 17673.52)],
    "work_reduction_other_max": 6500,       # con más de esto en otras rentas no hay reducción
    "declare_limit": 22000,
    "declare_limit_payers": 15876,
    "declare_second_payer": 1500,
}

YEARS = {
    2026: {
        **_COMMON,
        "low_wage_max": 590.89, "low_wage_from": 17094,
        "ss_rate": .0650, "ss_max_base": 5101.20,
        # Cuota de solidaridad del trabajador: (desde qué parte por encima de la base máxima, tipo).
        "solidarity": [(0, .0019), (.10, .0021), (.50, .0024)],
        "note": "",
    },
    2027: {
        **_COMMON,
        "low_wage_max": 1033.58, "low_wage_from": 18004,
        "ss_rate": .0652, "ss_max_base": 5341.20,
        "solidarity": [(0, .0023), (.10, .0025), (.50, .0029)],
        "note": "La base máxima de cotización de 2027 es provisional.",
    },
}


def for_year(year: int, region: str = "galicia") -> tuple[dict, int]:
    """Las cifras de un año y una comunidad, y de qué año son (el último cargado que no lo supere, o el primero)."""
    known = max((y for y in YEARS if y <= year), default=min(YEARS))
    return {**YEARS[known], **REGIONS[region]}, known
