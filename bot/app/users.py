"""Quién puede hablar con el bot y quién es admin. Los permisos de cada dominio
los decide cada servicio; aquí solo vive la identidad.

users.json (no versionado): {"users": {"<telegram_id>": {"name": "Adri", "role": "admin"}}}
Se recarga cuando cambia su fecha de modificación.
"""

import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BotUser:
    telegram_id: str
    name: str
    role: str

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


class BotUsers:
    def __init__(self, path: Path):
        self.path = path
        self._mtime: float | None = None
        self._users: dict[str, BotUser] = {}
        self._lock = threading.Lock()

    def all(self) -> dict[str, BotUser]:
        with self._lock:
            try:
                mtime = self.path.stat().st_mtime
            except FileNotFoundError:
                logger.warning("No existe el fichero de usuarios %s", self.path)
                self._users, self._mtime = {}, None
                return self._users
            if mtime != self._mtime:
                try:
                    raw = json.loads(self.path.read_text(encoding="utf-8")).get("users", {})
                    self._users = {
                        str(tid): BotUser(str(tid), str(u.get("name", "")).strip() or str(tid),
                                          str(u.get("role", "user")).strip().lower())
                        for tid, u in raw.items() if isinstance(u, dict)
                    }
                except (OSError, ValueError, AttributeError) as exc:
                    logger.error("No se pudo leer %s: %s", self.path, exc)
                    self._users = {}
                self._mtime = mtime
            return self._users

    def get(self, telegram_id: str) -> BotUser | None:
        return self.all().get(str(telegram_id))

    def admins(self) -> list[BotUser]:
        return [u for u in self.all().values() if u.is_admin]
