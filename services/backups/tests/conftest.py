import os
import tempfile
from pathlib import Path

from pyrage import x25519

# La configuración se lee al importar: fijarla antes de importar la app. Un repo falso en un temporal.
_tmp = Path(tempfile.mkdtemp())
IDENTITY = x25519.Identity.generate()
os.environ.update({
    "INTERNAL_TOKEN": "test-token",
    "TIMEZONE": "Europe/Madrid",
    "VBH_ROOT": str(_tmp / "repo"),
    "BACKUPS_DIR": str(_tmp / "backups"),
    "BACKUP_PUBLIC_KEY": str(IDENTITY.to_public()),
    "BOT_URL": "",
    "BACKUP_LOG_DAYS": "",
})
