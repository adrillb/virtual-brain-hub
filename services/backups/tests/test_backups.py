import io
import json
import shutil
import sqlite3
import tarfile
from datetime import date, datetime

import pyrage
import pytest
from fastapi.testclient import TestClient

from app import backup, config, service
from app.main import app
from conftest import IDENTITY

H = {"X-Internal-Token": "test-token"}


@pytest.fixture(autouse=True)
def fake_repo():
    root = config.ROOT
    shutil.rmtree(root, ignore_errors=True)
    shutil.rmtree(config.BACKUPS_DIR, ignore_errors=True)
    for rel in ("services/finances", "services/todos", "services/archive", "bot", "web/gateway", "services/tasks", "bot/.venv"):
        (root / rel).mkdir(parents=True, exist_ok=True)
    # finanzas en modo WAL y con la conexión abierta: lo escrito sigue en el -wal, no en el .db.
    con = sqlite3.connect(root / "services/finances/finances.db")
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA wal_autocheckpoint=0")
    con.execute("CREATE TABLE transactions (id TEXT, deleted_at TEXT)")
    con.executemany("INSERT INTO transactions VALUES (?, NULL)", [(str(i),) for i in range(25)])
    con.commit()
    t = sqlite3.connect(root / "services/todos/todos.db")
    t.executescript("CREATE TABLE todos (id INT, done_at TEXT, deleted_at TEXT);"
                    "CREATE TABLE reminders (id INT, next_at TEXT, deleted_at TEXT);"
                    "INSERT INTO todos VALUES (1, NULL, NULL), (2, 'x', NULL); INSERT INTO reminders VALUES (1, '2027', NULL);")
    t.commit()
    t.close()
    a = sqlite3.connect(root / "services/archive/archive.db")
    a.executescript("CREATE TABLE entries (id INT, deleted_at TEXT); INSERT INTO entries VALUES (1, NULL), (2, 'x');")
    a.close()
    (root / "web/gateway/appearance.json").write_text('{"web": {}}')
    (root / ".env").write_text("INTERNAL_TOKEN=secreto")
    (root / "bot/users.json").write_text("{}")
    (root / "bot/.venv/.env").write_text("no")              # dentro de un venv: no entra
    yield con
    con.close()


def open_backup(name: str) -> dict[str, bytes]:
    raw = pyrage.decrypt((config.BACKUPS_DIR / name).read_bytes(), [IDENTITY])
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        return {m.name: tar.extractfile(m).read() for m in tar.getmembers()}


def test_create_encrypts_everything_including_wal_data(fake_repo, tmp_path):
    assert (config.ROOT / "services/finances/finances.db-wal").stat().st_size > 0
    r = backup.create("daily")
    assert r["counts"]["movimientos"] == 25 and r["counts"]["todos_pendientes"] == 1 and r["counts"]["avisos"] == 1
    assert r["counts"]["fichas_archivo"] == 1
    raw = (config.BACKUPS_DIR / r["file"]).read_bytes()
    assert b"secreto" not in raw and b"SQLite" not in raw                     # cifrado
    files = open_backup(r["file"])
    assert {"manifest.json", "db/finances.db", "db/todos.db", "db/archive.db", "settings/web/gateway/appearance.json",
            "secrets/.env", "secrets/bot/users.json"} <= set(files)
    assert not any(".venv" in k for k in files) and "db/bot.db" not in files   # el bot no tiene BD aquí
    db = tmp_path / "f.db"
    db.write_bytes(files["db/finances.db"])
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 25
    manifest = json.loads(files["manifest.json"])
    assert manifest["reason"] == "daily" and manifest["files"]["secrets/.env"]["bytes"] == len(b"INTERNAL_TOKEN=secreto")
    assert "25 movimientos" in backup.caption(r) and "2 ToDos" in backup.caption(r)


def test_no_key_no_backup(monkeypatch):
    monkeypatch.setattr(config, "PUBLIC_KEY", "")
    with pytest.raises(Exception, match="BACKUP_PUBLIC_KEY"):
        backup.create()
    assert not config.BACKUPS_DIR.exists() or not backup.list_files()


def test_retention_48_hours_7_daily_4_weekly_12_monthly():
    config.BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    start = date(2025, 1, 1)
    names = []
    for i in range(0, 730):                                  # dos años, una copia al día y una extra
        d = date.fromordinal(start.toordinal() + i)
        for hm in ("0330", "1500"):
            n = f"vbh-backup-{d}_{hm}.tar.gz.age"
            (config.BACKUPS_DIR / n).write_bytes(b"x")
            names.append(n)
    backup.prune(datetime(2026, 12, 31, 16, 0))
    left = {f["file"] for f in backup.list_files()}
    assert 12 <= len(left) <= 2 + 7 + 4 + 12
    # De las últimas 48 h, todas; de antes, solo la última del día.
    assert {n[11:26] for n in left if n >= "vbh-backup-2026-12-29"} == {
        "2026-12-31_1500", "2026-12-31_0330", "2026-12-30_1500", "2026-12-30_0330", "2026-12-29_1500"}
    assert all(f"vbh-backup-2026-12-{d:02d}_1500.tar.gz.age" in left for d in range(25, 32))
    assert "vbh-backup-2026-01-31_1500.tar.gz.age" in left                      # mensual de hace 11 meses
    assert not any(n.startswith("vbh-backup-2025-") for n in left)


def test_channel_rotation_keeps_sundays_and_first_of_month():
    sent, deleted = [], []
    data = service.load()

    def send(body):
        sent.append(body)
        return 100 + len(sent)

    def delete(mid):
        if mid == 101:
            raise RuntimeError("message can't be deleted")      # más de 48 h
        deleted.append(mid)

    days = ["2026-12-19", "2026-12-20", "2026-12-21", "2026-12-21", "2026-12-22", "2027-01-01", "2027-01-02"]
    config.BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    for d in days:
        rec = {"file": f"vbh-backup-{d}_0330.tar.gz.age", "bytes": 1, "at": f"{d}T03:30:00+01:00", "counts": {}}
        (config.BACKUPS_DIR / rec["file"]).write_bytes(b"x")
        assert service.send_to_channel(rec, data, send, delete)["ok"]
    by_id = {m["message_id"]: m for m in data["channel_messages"]}
    # 101 (sáb 19) no se pudo borrar; 102 (dom 20) se queda; 103 sustituida por 104 el mismo día;
    # 104 (lun 21) borrada por la del 22; 105 (22) borrada por la del 1; 106 (día 1) se queda; 107 la última.
    assert by_id[101].get("stuck") and not by_id[102].get("deleted")
    assert deleted == [103, 104, 105]
    assert [m["message_id"] for m in data["channel_messages"] if not m.get("deleted")] == [101, 102, 106, 107]
    assert sent[0]["caption"].startswith("🗄️ Copia del 19/12/2026")


def test_due_and_settings():
    data = service.load()
    assert data["settings"] == {"time": "03:30", "channel": True}
    now = datetime(2026, 12, 22, 3, 31)
    assert service.due(data, now, -1e9, 0) and not service.due(data, datetime(2026, 12, 22, 3, 29), -1e9, 0)
    assert not service.due({**data, "last_daily_date": "2026-12-22"}, now, -1e9, 0)
    assert not service.due(data, now, 0, 60)                                   # reintento: cada 30 min
    with pytest.raises(Exception):
        service.update_settings({"time": "3:30"})
    assert service.update_settings({"time": "04:15", "channel": False}) == {"time": "04:15", "channel": False}


def test_api_run_and_status():
    client = TestClient(app)
    assert client.get("/api/status").status_code == 401
    s = client.get("/api/status", headers=H).json()
    assert s["last"] is None and s["files"] == [] and s["key_configured"]
    r = client.post("/api/run", headers=H, json={"channel": True}).json()
    assert r["record"]["ok"] and r["record"]["reason"] == "manual" and "channel" not in r["record"]   # sin BOT_URL
    assert r["status"]["files"][0]["file"] == r["record"]["file"] and r["status"]["last_ok_at"] == r["record"]["at"]
    assert r["record"]["file"].endswith("-manual.tar.gz.age")


def test_pre_deploy_backup_goes_to_the_channel_and_replaces_todays(monkeypatch, capsys):
    from app import cli
    calls = []

    def bot(path, body):
        calls.append((path, body))
        return {"message_id": 10 + len(calls)} if path == "/backup/send" else {"deleted": True}

    monkeypatch.setattr(config, "BOT_URL", "http://bot")
    monkeypatch.setattr(service, "_bot", bot)
    service.run("daily")
    monkeypatch.setattr("sys.argv", ["cli", "pre-deploy"])
    assert cli.main() == 0 and "en el canal" in capsys.readouterr().out
    assert [p for p, _ in calls] == ["/backup/send", "/backup/send", "/backup/delete"]
    assert "antes de desplegar" in calls[1][1]["caption"] and calls[2][1] == {"message_id": 11}

    def down(path, body):
        raise RuntimeError("bot caído")

    monkeypatch.setattr(service, "_bot", down)                 # el bot no contesta: la copia vale igual
    assert cli.main() == 0 and "no se pudo subir" in capsys.readouterr().out


def test_failed_backup_is_recorded(monkeypatch):
    monkeypatch.setattr(config, "DATABASES", {"x": config.ROOT / "nada.db"})
    r = service.run("daily")
    assert not r["ok"] and "base de datos" in r["error"]
    assert service.load()["last"]["ok"] is False and "last_daily_date" not in service.load()


def test_restore_roundtrip(fake_repo, tmp_path, monkeypatch):
    """Copia real -> descifrar con la clave -> script de la Pi en un repo falso (systemctl simulado)."""
    import subprocess

    from app import restore
    r = backup.create("daily")
    files = restore.decrypt(config.BACKUPS_DIR / r["file"], str(IDENTITY))
    assert json.loads(files["manifest.json"])["counts"]["movimientos"] == 25
    with pytest.raises(Exception):
        restore.decrypt(config.BACKUPS_DIR / r["file"], str(type(IDENTITY).generate()))   # otra clave: no abre

    chosen = restore.select(files, ["finances", "secrets"])
    assert set(chosen) == {"db/finances.db", "secrets/.env", "secrets/bot/users.json"}
    targets = sorted(restore.target_of(n) for n in chosen)
    units = sorted({u for t in targets for u in restore.unit_of(t)})
    assert "vbh-svc@finances" in units and "vbh-bot" in units

    # Repo "de la Pi" con datos que han cambiado después de la copia.
    pi = tmp_path / "pi"
    shutil.copytree(config.ROOT, pi, ignore=shutil.ignore_patterns(".venv"))
    con = sqlite3.connect(pi / "services/finances/finances.db")
    con.execute("DELETE FROM transactions")
    con.commit()
    con.close()
    (pi / ".env").write_text("INTERNAL_TOKEN=otro")
    (pi / "services/finances/finances.db-wal").write_bytes(b"wal viejo")      # no puede quedarse junto a la BD nueva
    home = tmp_path / "home"
    stamp = "20261222-120000"
    for name, data in chosen.items():
        out = home / f"vbh-restore-{stamp}/nuevo/{restore.target_of(name)}"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
    log = tmp_path / "systemctl.log"
    stub = tmp_path / "systemctl"
    stub.write_text(f'#!/bin/sh\necho "$@" >> {log}\n')
    stub.chmod(0o755)
    res = subprocess.run(["bash", "-c", restore.remote_script(stamp, targets, units)], cwd=pi, capture_output=True, text=True,
                         env={"HOME": str(home), "SYSTEMCTL": str(stub), "PATH": "/usr/bin:/bin"})
    assert res.returncode == 0, res.stderr
    assert sqlite3.connect(pi / "services/finances/finances.db").execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 25
    assert (pi / ".env").read_text() == "INTERNAL_TOKEN=secreto"
    assert (home / f"vbh-restore-{stamp}/antes/.env").read_text() == "INTERNAL_TOKEN=otro"          # apartado, no borrado
    assert (home / f"vbh-restore-{stamp}/antes/services/finances/finances.db").exists()
    assert (home / f"vbh-restore-{stamp}/antes/services/finances/finances.db-wal").exists()      # el -wal viejo, apartado
    calls = log.read_text().splitlines()
    assert calls[0].startswith("stop") and calls[1].startswith("start") and "vbh-svc@finances" in calls[0]


def test_restore_rejects_bad_paths():
    from app import restore
    assert restore.target_of("logs/journal.txt") is None and restore.target_of("manifest.json") is None
    with pytest.raises(SystemExit):
        restore.target_of("secrets/../../etc/passwd")
