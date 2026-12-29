import os
import tempfile
from pathlib import Path

# La configuración se lee al importar: fijarla antes de importar la app.
os.environ.update({"INTERNAL_TOKEN": "test-token", "ARCHIVE_USER_IDS": "1", "TIMEZONE": "Europe/Madrid",
                   "ARCHIVE_DB_FILE": str(Path(tempfile.mkdtemp()) / "archive.db")})
