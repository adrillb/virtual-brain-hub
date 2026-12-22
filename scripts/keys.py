#!/usr/bin/env python3
"""Todas las claves del proyecto, agrupadas, desde el PC.

    ./scripts/keys.py          # inventario: qué hay, para qué sirve y qué falta (nunca enseña valores)
    ./scripts/keys.py copy     # copia al portapapeles una nota con todas, para el gestor de contraseñas

`copy` no crea ningún fichero, pide confirmación, deja la nota fuera del historial del portapapeles de Windows y
lo vacía a los 90 segundos.
"""

import base64
import re
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLEAR_S = 90

# (fichero, variable, para qué, dónde se renueva)
KEYS = [
    ("Servicios de fuera", [
        (".env", "OPENAI_API_KEY", "El bot: mensajes y audios", "platform.openai.com > API keys"),
        ("bot/.env", "OPENAI_ADMIN_KEY", "Consumo real en la sección Bot", "platform.openai.com > Organization > Admin keys"),
        ("bot/.env", "BOT_TELEGRAM_TOKEN", "El bot de Telegram", "@BotFather > /revoke"),
        ("bot/.env", "BOT_TELEGRAM_TOKEN_TEST", "El bot de pruebas", "@BotFather > /revoke"),
        (".env", "MEISTERTASK_TOKEN", "Las tareas de MeisterTask", "MeisterTask > cuenta > API / tokens personales"),
    ]),
    ("Internas de la plataforma", [
        (".env", "INTERNAL_TOKEN", "Con lo que se reconocen los servicios entre sí",
         'python3 -c "import secrets; print(secrets.token_urlsafe(32))"'),
        ("web/gateway/.env", "WEB_SESSION_SECRET", "Firma las sesiones de la web (cambiarla las cierra todas)", "igual que la anterior"),
        ("web/gateway/.env", "WEB_PASSWORD_HASH", "Huella de la contraseña de la web; la contraseña no se puede sacar de aquí",
         "cd web/gateway && .venv/bin/python -m app.hashpw"),
    ]),
]
# Las que solo sabe el usuario: no están en ningún fichero del proyecto.
MANUAL = [
    ("Clave privada de las copias", "Empieza por AGE-SECRET-KEY-. Abre las copias de Telegram y la imagen de la SD. No se puede renovar ni recuperar"),
    ("Contraseña de la web", "La de entrar en el centro de control"),
    ("Contraseña de la Pi", "Usuario de la Raspberry: sudo, y entrar con pantalla y teclado"),
    ("Cuenta de Tailscale", "Acceso desde fuera de casa"),
    ("Cuenta de GitHub", "El código"),
    ("Cuentas de OpenAI, MeisterTask, Telegram y Microsoft", "Con ellas se renuevan las claves de arriba"),
]

# Texto por stdin (en base64) y marcas para que Windows no lo guarde en el historial ni lo sincronice en la nube.
PS_COPY = """
Add-Type -AssemblyName System.Windows.Forms
$t = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd()))
$d = New-Object Windows.Forms.DataObject
$d.SetText($t)
foreach ($f in 'ExcludeClipboardContentFromMonitorProcessing','CanIncludeInClipboardHistory','CanUploadToCloudClipboard') {
  $d.SetData($f, (New-Object IO.MemoryStream(,[BitConverter]::GetBytes(0)))) }
[Windows.Forms.Clipboard]::SetDataObject($d, $true)
"""
# Solo lo vacía si sigue siendo la nota: si ya se ha copiado otra cosa, no se toca.
PS_CLEAR = """
Add-Type -AssemblyName System.Windows.Forms
if ([Windows.Forms.Clipboard]::GetText().StartsWith('VIRTUAL BRAIN HUB')) { [Windows.Forms.Clipboard]::Clear() }
"""


def read_env(rel: str) -> dict[str, str]:
    try:
        lines = (ROOT / rel).read_text().splitlines()
    except OSError:
        return {}
    pairs = (re.match(r"\s*(?:export\s+)?([A-Z][A-Z0-9_]*)=(.*)", line) for line in lines)
    return {m[1]: m[2].strip().strip("\"'") for m in pairs if m}


def powershell(script: str, text: str = "") -> bool:
    encoded = base64.b64encode(script.encode("utf-16-le")).decode()
    r = subprocess.run(["powershell.exe", "-NoProfile", "-STA", "-EncodedCommand", encoded],
                       input=base64.b64encode(text.encode()).decode(), text=True, capture_output=True, timeout=40)
    return r.returncode == 0


def inventory() -> int:
    missing = 0
    for title, keys in KEYS:
        print(f"\n{title}")
        for rel, name, use, renew in keys:
            ok = bool(read_env(rel).get(name))
            missing += not ok
            print(f"  {'✓' if ok else '✗ FALTA'} {name}  ({rel})\n      {use}\n      Renovar: {renew}")
    print("\nSolo las tienes tú")
    for name, use in MANUAL:
        print(f"  · {name}\n      {use}")
    for path in sorted({rel for _, keys in KEYS for rel, *_ in keys}):
        f = ROOT / path
        if f.exists() and f.stat().st_mode & 0o077:
            print(f"\n⚠ Otros usuarios del PC pueden leer {path}: chmod 600 {path}")
    return missing


def note() -> str:
    out = [f"VIRTUAL BRAIN HUB: claves ({date.today():%d/%m/%Y})"]
    for title, keys in KEYS:
        out += ["", f"== {title} =="]
        for rel, name, use, renew in keys:
            out += [f"# {use}. Fichero: {rel}. Renovar: {renew}", f"{name}={read_env(rel).get(name, '')}"]
    out += ["", "== Rellenar a mano =="]
    for name, use in MANUAL:
        out += [f"# {use}", f"{name}: "]
    return "\r\n".join(out) + "\r\n"


def copy() -> int:
    print("Se van a copiar al portapapeles TODAS las claves del proyecto, sin cifrar.")
    print("Ten abierta una nota segura en tu gestor de contraseñas. No las pegues en ningún otro sitio.")
    if input("Escribe «si» para copiarlas: ").strip().lower() not in ("si", "sí"):
        print("No se ha copiado nada.")
        return 1
    if not powershell(PS_COPY, note()):
        print("No se ha podido usar el portapapeles de Windows.")
        return 1
    print(f"Copiadas. Pégalas ahora: el portapapeles se vacía en {CLEAR_S} segundos (Enter para vaciarlo ya).", flush=True)
    try:
        import select
        select.select([sys.stdin], [], [], CLEAR_S)
    except KeyboardInterrupt:
        pass
    ok = powershell(PS_CLEAR) or (time.sleep(1) or powershell(PS_CLEAR))
    print("Portapapeles vaciado." if ok else "¡No se ha podido vaciar! Copia cualquier otra cosa para borrarlo.")
    return 0


if __name__ == "__main__":
    match sys.argv[1:]:
        case []:
            sys.exit(1 if inventory() else 0)
        case ["copy"]:
            sys.exit(copy())
        case _:
            print(__doc__)
            sys.exit(2)
