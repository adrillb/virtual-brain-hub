"""Estado de la Raspberry leído de /proc y /sys (sin dependencias ni sudo)."""

import shutil
from pathlib import Path


def _read(path: str) -> str | None:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def temperature_c() -> float | None:
    raw = _read("/sys/class/thermal/thermal_zone0/temp")
    return round(int(raw) / 1000, 1) if raw and raw.isdigit() else None


def memory_mb() -> dict | None:
    raw = _read("/proc/meminfo")
    if not raw:
        return None
    info = {}
    for line in raw.splitlines():
        key, _, rest = line.partition(":")
        info[key] = int(rest.split()[0]) // 1024
    total, available = info.get("MemTotal"), info.get("MemAvailable")
    if total is None or available is None:
        return None
    return {"total": total, "available": available, "used": total - available,
            "swap_total": info.get("SwapTotal", 0), "swap_used": info.get("SwapTotal", 0) - info.get("SwapFree", 0)}


def load_avg() -> list[float] | None:
    raw = _read("/proc/loadavg")
    return [float(x) for x in raw.split()[:3]] if raw else None


def uptime_s() -> int | None:
    raw = _read("/proc/uptime")
    return int(float(raw.split()[0])) if raw else None


def disk_gb(path: str = "/") -> dict:
    usage = shutil.disk_usage(path)
    gb = lambda b: round(b / 1024**3, 1)  # noqa: E731
    return {"total": gb(usage.total), "used": gb(usage.used), "free": gb(usage.free)}


def snapshot() -> dict:
    return {
        "temperature_c": temperature_c(),
        "memory_mb": memory_mb(),
        "load_avg": load_avg(),
        "uptime_s": uptime_s(),
        "disk_gb": disk_gb(),
    }
