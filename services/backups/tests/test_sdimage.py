import io
import json
import os
import shutil
import time

import pyrage
import pytest
from fastapi.testclient import TestClient

from app import config, sdimage
from app.main import app
from conftest import IDENTITY

H = {"X-Internal-Token": "test-token"}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    shutil.rmtree(config.SDIMAGE_DIR, ignore_errors=True)
    config.SDIMAGE_STATUS.unlink(missing_ok=True)
    monkeypatch.setattr(sdimage, "_unit_active", lambda: False)


def root_says(stage, ago=0, error=None):
    now = int(time.time()) - ago
    config.SDIMAGE_STATUS.write_text(json.dumps({"stage": stage, "error": error, "started": now, "at": now}))


def make_image(content=b"imagen" * 100_000):
    sdimage.encrypt(io.BytesIO(content))
    return sdimage.finish(len(content))


def test_request_from_the_web_once():
    with TestClient(app) as c:
        assert c.get("/api/sd-image", headers=H).json()["state"] == "idle"
        assert c.post("/api/sd-image", headers=H).json()["state"] == "requested"
        assert c.post("/api/sd-image", headers=H).status_code == 409
        assert c.post("/api/sd-image").status_code == 401
        # Nadie la atiende (unidad sin instalar): se dice, y se puede volver a pedir.
        old = time.time() - 200
        os.utime(config.SDIMAGE_DIR / "request", (old, old))
        assert c.get("/api/sd-image", headers=H).json()["state"] == "error"
        assert c.post("/api/sd-image", headers=H).json()["state"] == "requested"


def test_progress_error_and_power_cut(monkeypatch):
    root_says("copying")
    assert sdimage.status()["state"] == "copying"
    root_says("compressing", ago=600)
    assert "interrumpió" in sdimage.status()["error"]
    monkeypatch.setattr(sdimage, "_unit_active", lambda: True)
    assert sdimage.status()["state"] == "compressing"
    root_says("error", ago=5, error="sin sitio")
    assert sdimage.status()["error"] == "sin sitio"
    make_image()                                     # una buena posterior borra el error
    assert sdimage.status()["state"] == "ready"


def test_encrypted_image_until_the_pc_has_it():
    content = os.urandom(300_000)
    record = make_image(content)
    path = config.SDIMAGE_DIR / record["file"]
    out = io.BytesIO()
    pyrage.decrypt_io(io.BytesIO(path.read_bytes()), out, [IDENTITY])
    assert out.getvalue() == content
    assert record["bytes"] == path.stat().st_size and path.stat().st_mode & 0o077 == 0
    with pytest.raises(ValueError):
        sdimage.saved("../../etc/passwd")
    assert path.exists()
    sdimage.saved(record["file"])
    st = sdimage.status()
    assert not path.exists() and st["state"] == "idle" and st["saved"]["file"] == record["file"]


def test_a_failed_image_keeps_the_pending_one():
    record = make_image()
    sdimage.encrypt(io.BytesIO(b"a medias"))
    sdimage.discard()
    assert sdimage.status()["image"]["file"] == record["file"]
    assert not (config.SDIMAGE_DIR / "image.part").exists()
