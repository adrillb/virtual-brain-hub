"""Copia desde la línea de comandos (deploy.sh la usa antes de reiniciar servicios):

    .venv/bin/python -m app.cli [motivo]      # p. ej. pre-deploy; solo en la Pi, sin canal
"""

import sys

from . import service


def main() -> int:
    reason = sys.argv[1] if len(sys.argv) > 1 else "manual"
    record = service.run(reason, to_channel=False)
    if record["ok"]:
        print(f"Copia hecha: {record['file']} ({max(1, record['bytes'] // 1024)} KB)")
        return 0
    print(f"La copia ha fallado: {record['error']}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
