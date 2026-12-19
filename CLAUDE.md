# CLAUDE.md

virtual-brain-hub: microservicios sencillos en una Raspberry Pi 4 (1-2 GB RAM), sucesor de `../virtual-brain`
(que sigue en producción y no se toca). Plan y decisiones: `docs/ROADMAP.md`. README: cómo crear y desplegar servicios.

Reglas de diseño:
- Un servicio por dominio en `services/<x>/`, con su venv, su `.env` y su SQLite. Nunca leer la base de otro servicio: usar su API.
- `libs/svc_common` es lo único compartido y debe seguir siendo pequeño.
- Cada servicio aplica sus propios permisos a partir de `X-User-Id`; el bot no conoce los dominios.
- Memoria: 1 worker uvicorn por servicio, sin dependencias pesadas si hay alternativa; límites en la unit systemd.
- Textos para el usuario, descripciones de tools y logs en español.
- Las tools síncronas se ejecutan en threadpool; poner timeout a toda llamada HTTP saliente.

Tests (cada servicio con su venv, ver README):
- `services/hello/.venv/bin/python -m pytest libs/svc_common/tests`
- `cd services/tasks && .venv/bin/python -m pytest tests` (MeisterTask simulado en `tests/conftest.py`)
- `cd bot && .venv/bin/python -m pytest tests` (servicios y OpenAI simulados)

bot: no conoce dominios. Tools con prefijo `<servicio>__<tool>`; prompt = base + fecha/hora + `/prompt-context` de
cada servicio. Un servicio caído se omite y se avisa al LLM. Lógica en `core.py`/`agent.py`, Telegram solo en `main.py`.

tasks-svc: toda tool de escritura nueva necesita una regla en `permissions.authorize` (si no, se rechaza) y,
si devuelve listas, filtrado en `permissions.filter_result`. Config personal no versionada: `users.json`, `prompt_rules.txt`.
