"""Apariencia: los colores que eliges en Ajustes (web y app de gastos), compartidos entre dispositivos.

Solo se guarda lo que cambias respecto al estilo elegido; los valores por defecto viven en la SPA.
Se valida la forma (claves conocidas y colores #rrggbb) para que el fichero no crezca ni guarde basura.
"""

import json
import os
import re
import tempfile
import threading

from svc_common import ServiceError

from . import config

PRESETS = {"pantone", "classic"}
WEB_KEYS = {"inicio", "todos", "finanzas", "gastos", "tareas", "archivo", "bot", "sistema"}
MONEY_KEYS = {"primary", "income", "expense", "set_aside", "bg", "ink"}
CATEGORY_ID = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
MAX_CATEGORIES = 60
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

# Ajustes > Web: modo claro/oscuro y qué secciones se ven (menú e Inicio) y en qué orden.
MODES = {"auto", "light", "dark"}
LAYOUT_KEYS = ["todos", "finanzas", "gastos", "tareas", "archivo", "bot", "sistema"]
DEFAULT_LAYOUT = {"mode": "auto", "order": LAYOUT_KEYS, "hidden_menu": ["gastos"], "hidden_home": [], "day": True}

DEFAULT = {"web": {"preset": "pantone", "sections": {}}, "money": {"preset": "pantone", "colors": {}},
           "categories": {}, "layout": DEFAULT_LAYOUT}

_lock = threading.Lock()


def _colors(value, allowed: set[str] | None, where: str) -> dict:
    if not isinstance(value, dict):
        raise ServiceError("bad_appearance", f"{where} debe ser un objeto", 422)
    if allowed is None and len(value) > MAX_CATEGORIES:
        raise ServiceError("bad_appearance", f"Demasiadas entradas en {where}", 422)
    out = {}
    for key, color in value.items():
        if allowed is not None and key not in allowed:
            raise ServiceError("bad_appearance", f"Clave desconocida en {where}: {key}", 422)
        if allowed is None and not (isinstance(key, str) and CATEGORY_ID.match(key)):
            raise ServiceError("bad_appearance", f"Categoría no válida: {key}", 422)
        if not (isinstance(color, str) and HEX.match(color)):
            raise ServiceError("bad_appearance", f"Color no válido para {key}: usa #rrggbb", 422)
        out[key] = color.lower()
    return out


def _preset(value, where: str) -> str:
    if value not in PRESETS:
        raise ServiceError("bad_appearance", f"Estilo desconocido en {where}: {value}", 422)
    return value


def _keys(value, where: str) -> list[str]:
    if not isinstance(value, list) or any(k not in LAYOUT_KEYS for k in value):
        raise ServiceError("bad_appearance", f"{where}: secciones desconocidas", 422)
    return list(dict.fromkeys(value))


def _layout(value) -> dict:
    if not isinstance(value, dict):
        raise ServiceError("bad_appearance", "layout debe ser un objeto", 422)
    mode = value.get("mode", "auto")
    if mode not in MODES:
        raise ServiceError("bad_appearance", f"Modo desconocido: {mode}", 422)
    order = _keys(value.get("order", LAYOUT_KEYS), "layout.order")
    order += [k for k in LAYOUT_KEYS if k not in order]          # una sección nueva se añade al final
    return {"mode": mode, "order": order,
            "hidden_menu": _keys(value.get("hidden_menu", DEFAULT_LAYOUT["hidden_menu"]), "layout.hidden_menu"),
            "hidden_home": _keys(value.get("hidden_home", []), "layout.hidden_home"),
            "day": bool(value.get("day", True))}


def clean(body) -> dict:
    if not isinstance(body, dict):
        raise ServiceError("bad_appearance", "Se espera un objeto", 422)
    web = body.get("web") or {}
    money = body.get("money") or {}
    if not isinstance(web, dict) or not isinstance(money, dict):
        raise ServiceError("bad_appearance", "web y money deben ser objetos", 422)
    return {
        "web": {"preset": _preset(web.get("preset", "pantone"), "web"),
                "sections": _colors(web.get("sections") or {}, WEB_KEYS, "web.sections")},
        "money": {"preset": _preset(money.get("preset", "pantone"), "money"),
                  "colors": _colors(money.get("colors") or {}, MONEY_KEYS, "money.colors")},
        "categories": _colors(body.get("categories") or {}, None, "categories"),
        "layout": _layout(body.get("layout") or {}),
    }


def load() -> dict:
    try:
        return clean(json.loads(config.APPEARANCE_FILE.read_text()))
    except (OSError, ValueError, ServiceError):
        return json.loads(json.dumps(DEFAULT))


def save(body) -> dict:
    data = clean(body)
    path = config.APPEARANCE_FILE
    with _lock:
        # Escritura atómica: un fichero temporal en la misma carpeta y rename.
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".appearance-", suffix=".json")
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    return data
