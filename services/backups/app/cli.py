"""Copia desde la línea de comandos (deploy.sh la usa antes de reiniciar servicios):

    .venv/bin/python -m app.cli [motivo]      # p. ej. pre-deploy; también al canal, como la diaria
"""

import sys

from . import service


def main() -> int:
    reason = sys.argv[1] if len(sys.argv) > 1 else "manual"
    record = service.run(reason, to_channel=True)
    if record["ok"]:
        sent = record.get("channel")
        where = "" if sent is None else ", en el canal" if sent["ok"] else f"; no se pudo subir al canal: {sent['error']}"
        print(f"Copia hecha: {record['file']} ({max(1, record['bytes'] // 1024)} KB){where}")
        return 0
    print(f"La copia ha fallado: {record['error']}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
