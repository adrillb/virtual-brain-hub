"""Cifras fiscales por año: solo datos, sin cálculos (están en tax.py). Importes en euros.

Declaración individual, residente en Galicia. Cada enero: añadir el año con la fuente de cada cifra y un
caso de prueba. Un año sin cifras usa las del último cargado, y la pantalla lo avisa.

Fuentes: Ley 35/2006 (escalas, mínimos y reducción por trabajo); RDL 5/2026 y RDL 38/2026 (deducción por
salarios bajos de 2026 y 2027); Decreto Legislativo 1/2011 de Galicia (escala y mínimos autonómicos), con la
rebaja de 0,25 puntos de la ley de medidas fiscales de Galicia para 2027 (con efectos desde 1/1/2026).
"""

STATE = [(0, .095), (12450, .12), (20200, .15), (35200, .185), (60000, .225), (300000, .245)]
GALICIA = [(0, .0875), (12985.35, .114), (21068.60, .1465), (35200, .1815), (60000, .225)]
SAVINGS = [(0, .19), (6000, .21), (50000, .23), (200000, .27), (300000, .30)]

_COMMON = {
    "state": STATE,
    "region": GALICIA,
    "savings": SAVINGS,
    "min_state": 5550,
    "min_region": 5789,
    # Por hijo: 1.º, 2.º, 3.º y desde el 4.º.
    "children_state": [2400, 2700, 4000, 4500],
    "children_region": [2503, 2816, 4172, 4694],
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
        "note": "Incluye la rebaja del IRPF gallego aprobada en diciembre de 2026. Falta confirmarla en el DOG.",
    },
    2027: {
        **_COMMON,
        "low_wage_max": 1033.58, "low_wage_from": 18004,
        "ss_rate": .0652, "ss_max_base": 5341.20,
        "solidarity": [(0, .0023), (.10, .0025), (.50, .0029)],
        "note": "La base máxima de cotización de 2027 es provisional. La rebaja gallega está pendiente de confirmar en el DOG.",
    },
}


def for_year(year: int) -> tuple[dict, int]:
    """Las cifras de un año y de qué año son (el último cargado que no lo supere, o el primero)."""
    known = max((y for y in YEARS if y <= year), default=min(YEARS))
    return YEARS[known], known
