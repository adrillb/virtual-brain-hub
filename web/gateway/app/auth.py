"""Contraseña única y sesión en cookie firmada.

- La contraseña se guarda como hash scrypt en WEB_PASSWORD_HASH (ver app.hashpw).
- La cookie es "<caducidad>.<firma>"; la firma usa WEB_SESSION_SECRET y el propio hash, así que
  cambiar la contraseña cierra todas las sesiones abiertas.
- La de la demostración es otra cookie, firmada aparte: ninguna de las dos vale en lugar de la otra.
- Tras LOGIN_MAX_FAILURES fallos, la IP queda bloqueada LOGIN_LOCK_S segundos.
"""

import base64
import hashlib
import hmac
import secrets
import threading
import time

from . import config

COOKIE_NAME = "vbh_session"
DEMO_COOKIE_NAME = "vbh_demo"
_SCRYPT = {"n": 2**14, "r": 8, "p": 1}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    b64 = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")  # noqa: E731
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${b64(salt)}${b64(digest)}"


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def verify_password(password: str, stored: str | None = None) -> bool:
    stored = config.PASSWORD_HASH if stored is None else stored
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        candidate = hashlib.scrypt(password.encode(), salt=_b64decode(salt), dklen=32,
                                   n=int(n), r=int(r), p=int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate, _b64decode(digest))


def _signature(expires: int, kind: str = "v1") -> str:
    key = f"{config.SESSION_SECRET}|{config.PASSWORD_HASH}".encode()
    return hmac.new(key, f"{kind}.{expires}".encode(), hashlib.sha256).hexdigest()


def new_session() -> tuple[str, int]:
    """Devuelve (valor de la cookie, duración en segundos)."""
    return _new("v1", config.SESSION_DAYS * 86400)


def new_demo() -> tuple[str, int]:
    return _new("demo", config.DEMO_HOURS * 3600)


def _new(kind: str, max_age: int) -> tuple[str, int]:
    expires = int(time.time()) + max_age
    return f"{expires}.{_signature(expires, kind)}", max_age


def valid_session(cookie: str | None) -> bool:
    return _valid("v1", cookie)


def valid_demo(cookie: str | None) -> bool:
    return _valid("demo", cookie)


def _valid(kind: str, cookie: str | None) -> bool:
    if not cookie or not config.SESSION_SECRET:
        return False
    expires, _, signature = cookie.partition(".")
    if not expires.isdigit() or int(expires) < time.time():
        return False
    return hmac.compare_digest(signature, _signature(int(expires), kind))


class LoginLimiter:
    """Cuenta fallos por IP y bloquea temporalmente."""

    def __init__(self):
        self._failures: dict[str, tuple[int, float]] = {}
        self._lock = threading.Lock()

    def locked_for(self, ip: str) -> int:
        """Segundos que le quedan de bloqueo a la IP (0 si no está bloqueada)."""
        with self._lock:
            count, since = self._failures.get(ip, (0, 0.0))
            if count < config.LOGIN_MAX_FAILURES:
                return 0
            remaining = int(since + config.LOGIN_LOCK_S - time.time())
            if remaining <= 0:
                self._failures.pop(ip, None)
                return 0
            return remaining

    def failed(self, ip: str) -> None:
        with self._lock:
            count, since = self._failures.get(ip, (0, 0.0))
            if time.time() - since > config.LOGIN_LOCK_S:
                count = 0
            self._failures[ip] = (count + 1, time.time())

    def succeeded(self, ip: str) -> None:
        with self._lock:
            self._failures.pop(ip, None)


limiter = LoginLimiter()
