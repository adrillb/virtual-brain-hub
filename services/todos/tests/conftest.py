import os
import tempfile
from pathlib import Path

# La configuración se lee al importar: fijarla antes de importar la app.
_tmp = Path(tempfile.mkdtemp())
os.environ.update({
    "INTERNAL_TOKEN": "test-token",
    "TODOS_DB_FILE": str(_tmp / "todos.db"),
    "TODOS_USER_IDS": "1",
    "TIMEZONE": "Europe/Madrid",
    "TODOS_REVIEW_TIME": "",   # sin repaso salvo en su test (si no, saldría en los tick de los demás)
})
