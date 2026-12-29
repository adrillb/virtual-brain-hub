# virtual-brain-hub

Centro de control personal: servicios pequeños por dominio (tareas, ToDos, finanzas…), un bot de Telegram y una
web, corriendo 24/7 en una Raspberry Pi. Sucesor de `virtual-brain`.

- [docs/ROADMAP.md](docs/ROADMAP.md): decisiones de diseño, lo construido y lo pendiente.
- [docs/RECOVERY.md](docs/RECOVERY.md): qué hacer si se estropea la SD o la Pi.

## Estructura

```
libs/svc_common/   contrato común: token interno, errores JSON, /health, /tools
services/<x>/      un servicio de dominio = una carpeta, su venv, su .env, su SQLite
bot/               bot de Telegram (texto y voz) + OpenAI
web/gateway/       web-svc: contraseña, proxy a los servicios, vigilancia y SPA
web/spa/           la web y la app de gastos (React + Vite + Mantine)
scripts/           desarrollo, despliegue, claves, copias e imagen de la SD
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
| `tasks` | 8101 | MeisterTask: 27 tools, permisos por proyecto/sección (`users.json`) y resumen diario (`/api/daily-summary`), con los bloques de ToDos y Finanzas |
| `finances` | 8102 | Gastos, ingresos y apartados (SQLite), presupuestos y fijos con historial, deudas enlazadas a gastos, gastos por repartir, bucket list con ahorros enlazados, nóminas y estimación de la renta. Avisos de presupuesto. Importa y exporta el CSV de Monefy. 3 tools. Solo para `FINANCES_USER_IDS` |
| `todos` | 8103 | ToDos con plazo, etiquetas y lista de control; Objetivos con hitos; avisos por Telegram (también urgentes, que se repiten; todos se pueden aplazar) y cumpleaños y santos. 13 tools. Solo para `TODOS_USER_IDS` |
| `archive` | 8106 | Archivo: restaurantes, pelis, libros, recetas, viajes y planes, con las colecciones y campos que se quieran (Ajustes > Archivo). Sin tools por ahora. Importar: `python -m app.import_json`. Solo para `ARCHIVE_USER_IDS` |
| `backups` | 8104 | Copia diaria cifrada con `age` en la Pi y en un canal privado de Telegram, y la imagen completa de la SD a petición |
| `bot` | 8100 | Telegram (texto y voz) + OpenAI. Descubre tools y contexto de los servicios de `SERVICES` en cada mensaje. `/notify` (avisos con botones), `/api/interactions`, `/api/activity` y `/api/openai-usage` |
| `web` | 80 | Contraseña, sesión de 30 días, proxy a `/api/<servicio>/…`, vigilancia (servicios caídos, temperatura, disco, reinicios…), medida de la conexión y la SPA. Único componente que escucha fuera de localhost |
| `demo` | 8105 | La demostración con datos inventados. Solo está encendida mientras se usa y no lleva `.env` |

El bot lee `BOT_TELEGRAM_TOKEN`, no `TELEGRAM_TOKEN`, para no usar nunca por accidente el token del bot de
producción. Su `users.json` solo dice quién puede hablarle y quién es admin; los permisos son de cada servicio.

## Web (centro de control)

`web/gateway` es web-svc (FastAPI) y `web/spa` la SPA (React + Vite + Mantine): Inicio, ToDos
(con Objetivos y Avisos), Finanzas, Meister, Bot, Sistema y Ajustes, más la app de gastos (`/dinero`), que también
funciona sin conexión. En el móvil se instala como una app.

El proxy deja leer cualquier `/api/...`, pero solo escribir en las rutas de `ALLOWED_POSTS`
(`web/gateway/app/config.py`): al añadir un endpoint que cambie datos, hay que ponerlo ahí.

- Contraseña: `cd web/gateway && .venv/bin/python -m app.hashpw` y pega la línea en `web/gateway/.env`.
  Cambiarla cierra todas las sesiones. Tras 5 intentos fallidos, la IP queda bloqueada 15 minutos.
- En local: `./scripts/dev.sh tasks`, `./scripts/dev.sh web` (puerto 8080) y `cd web/spa && npm run dev`
  (Vite en el 5173 reenvía `/api` y `/auth` al 8080).
- Publicar en la Pi: `./scripts/deploy-web.sh <usuario>@<ip-de-la-pi>` compila en el PC y copia `dist/` por
  rsync; no hace falta reiniciar nada. La Pi no necesita Node.
- Desde fuera de casa: `sudo tailscale serve --bg 80` en la Pi publica la web con HTTPS en
  `https://<nombre-de-la-pi>.<tu-tailnet>.ts.net`, solo para tus dispositivos de Tailscale.

## Demostración

Ajustes > Web > «Ver demostración» enseña la web entera con datos inventados. La sesión de ese dispositivo se cambia por
una de demostración (cookie propia, 12 horas) con la que todo `/api` va a `services/demo`; para volver a los datos reales
hay que poner la contraseña.

- `services/demo` carga en un solo proceso (unos 75 MB) el código real de los servicios y de la web, con bases temporales
  que se crean desde el día de hoy, y simula Telegram, OpenAI, MeisterTask y el estado de la Pi. No conoce ninguna clave.
- La enciende `vbh-demo.socket` con la primera petición y se apaga tras 30 minutos sin uso. Cada vez que se entra, empieza de cero.
- En local: `./scripts/dev.sh demo` junto a `./scripts/dev.sh web`.
- Al añadir una función, añadir también sus datos de ejemplo en `services/demo/app/seed_*.py` y comprobarlos en `services/demo/tests`.

## Crear un servicio nuevo

1. Copia `services/hello` a `services/<nombre>` y cambia `SERVICE_NAME` y `PORT` en su `.env.example`.
2. Declara tools con `@registry.tool(...)` y endpoints en el router `api`.
3. Añade la línea `services/<nombre> vbh-svc@<nombre>` a `deploy/components`.
4. Añádelo a la demostración: `SERVICES` en `services/demo/app/runtime.py`, su módulo en `main.py` y sus datos.

## Desarrollo local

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

No arranques el bot en local con el token de producción: Telegram solo admite un proceso leyendo cada bot.

Tests, en cada carpeta (`services/<x>`, `bot`, `web/gateway`): `.venv/bin/python -m pytest -q`.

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

Después, en cada actualización, `git push` y el mismo `push-config.sh … --deploy` (solo reinstala y reinicia lo que
cambió, y antes hace una copia de seguridad). Si cambia la web, además `deploy-web.sh`; si solo cambia la web, basta
con eso.

## Mantenimiento

| Script | Para qué |
|---|---|
| `sync.sh` | poner el equipo al día con GitHub sin pisar nada; Claude Code lo lanza solo al empezar |
| `keys.py` | inventario de todas las claves, sin enseñarlas; `copy` las lleva al gestor de contraseñas |
| `restore.sh` | descifrar una copia de seguridad y restaurarla entera o por partes |
| `sd-image.sh` | recoger en el PC la imagen de la SD, comprobarla y abrirla para grabar una tarjeta nueva |
| `pi-wifi.sh` | pasar la wifi de la Pi a 2,4 GHz (`--undo` para volver atrás) |
| `switch-bot.sh` | `status` dice qué bot usa la Pi; `prod` y `test` cambian entre el de producción y el de pruebas |
