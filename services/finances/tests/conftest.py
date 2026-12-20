import os
import tempfile
from pathlib import Path

# La configuración se lee al importar: fijarla antes de importar la app.
_tmp = Path(tempfile.mkdtemp())
os.environ.update({
    "INTERNAL_TOKEN": "test-token",
    "FINANCES_DB_FILE": str(_tmp / "finances.db"),
    "FINANCES_USER_IDS": "1",
    "TIMEZONE": "Europe/Madrid",
})
