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

Tests: `services/hello/.venv/bin/python -m pytest libs/svc_common/tests` (ver README para crear el venv).
