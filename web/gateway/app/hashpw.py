"""Genera el hash de la contraseña de la web para WEB_PASSWORD_HASH.

    .venv/bin/python -m app.hashpw
"""

import getpass
import sys

from .auth import hash_password


def main() -> None:
    password = getpass.getpass("Contraseña de la web: ")
    if len(password) < 8:
        sys.exit("Usa al menos 8 caracteres.")
    if getpass.getpass("Repítela: ") != password:
        sys.exit("No coinciden.")
    # Entre comillas simples: el hash lleva $ y el shell (dev.sh) lo expandiría; systemd las quita.
    print(f"WEB_PASSWORD_HASH='{hash_password(password)}'")


if __name__ == "__main__":
    main()
