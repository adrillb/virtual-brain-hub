# virtual-brain-hub

Centro de control personal: servicios pequeños por dominio (tareas, finanzas…), un bot de Telegram y una web,
corriendo 24/7 en una Raspberry Pi. Sucesor de `virtual-brain`. El plan completo está en
[docs/ROADMAP.md](docs/ROADMAP.md).

## Estructura

```
libs/svc_common/   contrato común: token interno, errores JSON, /health, /tools
services/<x>/      un servicio de dominio = una carpeta, su venv, su .env, su SQLite
deploy/            units systemd, lista de componentes y deploy.sh
```

## Contrato de un servicio

Todas las rutas exigen `X-Internal-Token` (igual a `INTERNAL_TOKEN` del `.env` raíz) y solo escuchan en 127.0.0.1.

| Ruta | Uso |
|---|---|
| `GET /health` | estado, versión, uptime, memoria |
| `GET /tools` | tools para el LLM: `name`, `description`, `parameters` (JSON Schema), `access` (`read`/`write`). Con `X-User-Id`, solo las que ese usuario puede usar |
| `POST /tools/{name}` | ejecuta la tool; cuerpo = argumentos, cabecera `X-User-Id` obligatoria |
| `GET /prompt-context` | instrucciones del dominio para el prompt de sistema del bot (requiere `X-User-Id`) |
| `/api/...` | endpoints propios para los dashboards |

Errores: `{"error": {"code": "...", "message": "..."}}`. Cada servicio pasa a `create_service` sus ganchos:
`authorize(user_id, tool, args)` (permisos antes de ejecutar), `visible(user_id, tool)` (qué tools ve cada
usuario) y `prompt_context(user_id)`.

## Servicios

| Servicio | Puerto | Qué hace |
|---|---|---|
| `hello` | 8190 | plantilla |
| `tasks` | 8101 | MeisterTask: 27 tools, permisos por proyecto/sección (`users.json`), resumen diario, `/api/daily-summary`, `/api/dashboard` |
| `finances` | 8102 | Gastos, ingresos y apartados (SQLite), presupuestos y fijos con historial, deudas, bucket list. API para la app `/dinero` y `/api/dashboard` para la web, importador de CSV de Monefy, 3 tools. Solo para `FINANCES_USER_IDS` |
| `todos` | 8103 | ToDos con etiqueta temporal (hoy, 3 días, semana, mes, largo plazo) y etiquetas, y Objetivos con fecha, hitos y progreso opcionales. Sección ToDos de la web, 5 tools y bloque en el resumen diario. Solo para `TODOS_USER_IDS` |
| `bot` | 8100 | Telegram (texto y voz) + OpenAI. Descubre tools y contexto de los servicios de `SERVICES` en cada mensaje. `POST /notify`, `/api/interactions`, `/api/activity` (uso y coste estimado) |
| `web` | 80 | La web: contraseña, sesión de 30 días, proxy de solo lectura a `/api/<servicio>/…`, `/api/system` y la SPA. Único componente que escucha fuera de localhost |

El bot lee `BOT_TELEGRAM_TOKEN`, no `TELEGRAM_TOKEN`, para no usar nunca por accidente el token del bot de
producción. Su `users.json` solo dice quién puede hablarle y quién es admin; los permisos son de cada servicio.

## Web (centro de control)

`web/gateway` es web-svc (FastAPI) y `web/spa` la SPA (React + Vite + Mantine) con tres pantallas: Sistema,
Tareas y Bot. Solo lectura, salvo «enviar el resumen ahora».

- Contraseña: `cd web/gateway && .venv/bin/python -m app.hashpw` y pega la línea en `web/gateway/.env`.
  Cambiarla cierra todas las sesiones. Tras 5 intentos fallidos, la IP queda bloqueada 15 minutos.
- En local: `./scripts/dev.sh tasks`, `./scripts/dev.sh web` (puerto 8080) y `cd web/spa && npm run dev`
  (Vite en el 5173 reenvía `/api` y `/auth` al 8080).
- Publicar en la Pi: `./scripts/deploy-web.sh <usuario>@<ip-de-la-pi>` compila en el PC y copia `dist/` por
  rsync; no hace falta reiniciar nada. La Pi no necesita Node.
- Desde fuera de casa: `sudo tailscale serve --bg 80` en la Pi publica la web con HTTPS en
  `https://<nombre-de-la-pi>.<tu-tailnet>.ts.net`, solo para tus dispositivos de Tailscale.

## Crear un servicio nuevo

1. Copia `services/hello` a `services/<nombre>` y cambia `SERVICE_NAME` y `PORT` en su `.env.example`.
2. Declara tools con `@registry.tool(...)` y endpoints en el router `api`.
3. Añade la línea `services/<nombre> vbh-svc@<nombre>` a `deploy/components`.

## Desarrollo local

Con los `.env` creados: `./scripts/dev.sh tasks`, `./scripts/dev.sh bot` y, para llamar a mano,
`./scripts/call.sh tasks GET /tools <telegram_id>`.

```bash
cd services/hello
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -e "../../libs/svc_common[test]"
.venv/bin/python -m pytest ../../libs/svc_common/tests
INTERNAL_TOKEN=dev .venv/bin/uvicorn app.main:app --port 8190
curl -H "X-Internal-Token: dev" localhost:8190/health
```

Con los `.env` creados, los scripts de `scripts/` cargan las variables como systemd:

```bash
./scripts/dev.sh tasks                                         # arranca con recarga automática
./scripts/call.sh tasks POST /tools/get_projects <telegram_id> '{}'
```

## Despliegue en la Pi

Todo se hace desde el PC por SSH; en la Pi solo hay que activar SSH una vez.

Primera vez:

1. En la Pi: `sudo systemctl enable --now ssh` y apunta su IP (`hostname -I`).
2. En el PC, crea una clave y cópiala a la Pi (pedirá su contraseña por última vez):
   ```bash
   ssh-keygen -t ed25519
   ssh-copy-id <usuario>@<ip-de-la-pi>
   ```
3. Con los `.env`, `users.json` y `prompt_rules.txt` ya configurados en el PC:
   ```bash
   ./scripts/push-config.sh <usuario>@<ip-de-la-pi> --deploy
   ```
   Clona el repo en `~/Projects/virtual-brain-hub` (como en el PC) si no está, copia la configuración
   (permisos 600), instala las units y arranca todo. Si mueves el repo, `deploy.sh` reinstala las units y
   recrea los venvs solo.
   Con `--dry-run` muestra qué ficheros copiaría.

Después, en cada actualización: `ssh -t <usuario>@<ip-de-la-pi> 'cd ~/Projects/virtual-brain-hub && ./deploy/deploy.sh'`
(solo reinstala y reinicia lo que cambió). Si cambias la configuración, vuelve a ejecutar `push-config.sh`.

### Cambiar el bot de producción (fase 2)

El bot nuevo lee su token de `BOT_TELEGRAM_TOKEN` en `bot/.env`; el de producción está en
`TELEGRAM_TOKEN` del `.env` raíz. `scripts/switch-bot.sh` cambia uno por otro, copia la configuración,
reinicia el bot y comprueba con Telegram qué bot queda en uso (sin imprimir tokens):

```bash
./scripts/switch-bot.sh <usuario>@<ip-de-la-pi> status   # qué bot está usando
./scripts/switch-bot.sh <usuario>@<ip-de-la-pi> prod     # pasa a producción
./scripts/switch-bot.sh <usuario>@<ip-de-la-pi> test     # vuelta atrás al token de pruebas
```

Antes de `prod`:

1. El `virtual-brain` viejo tiene que estar parado: dos procesos no pueden leer el mismo bot. El script lo
   comprueba y se niega si sigue corriendo. El viejo no tiene unit systemd: se lanzaba a mano desde
   `~/Desktop/virtual-brain`, así que tras un reinicio de la Pi no vuelve solo.
2. `bot/users.json` debe tener a todos los usuarios reales (los mismos que `services/tasks/users.json`).
3. `DAILY_SUMMARY_TIME` en `services/tasks/.env` a la hora de siempre (06:30).

La primera vez que pasa a producción, el token de pruebas se guarda como `BOT_TELEGRAM_TOKEN_TEST` en
`bot/.env`, que es lo que usa `test` para volver atrás. Para recuperar el bot viejo tras `test`:
`cd ~/Desktop/virtual-brain && .venv/bin/python main.py` en la Pi.

Tras una semana sin incidencias, el bot viejo se archiva: se borra `~/Desktop/virtual-brain` de la Pi y se
archiva el repo `virtual-brain` en GitHub.
