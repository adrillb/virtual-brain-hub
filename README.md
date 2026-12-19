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
| `GET /tools` | tools para el LLM: `name`, `description`, `parameters` (JSON Schema), `access` (`read`/`write`) |
| `POST /tools/{name}` | ejecuta la tool; cuerpo = argumentos, cabecera `X-User-Id` obligatoria |
| `/api/...` | endpoints propios para los dashboards |

Errores: `{"error": {"code": "...", "message": "..."}}`. Cada servicio aplica sus permisos con un
`authorize(user_id, tool, args)` que pasa a `create_service`.

## Crear un servicio nuevo

1. Copia `services/hello` a `services/<nombre>` y cambia `SERVICE_NAME` y `PORT` en su `.env.example`.
2. Declara tools con `@registry.tool(...)` y endpoints en el router `api`.
3. Añade la línea `services/<nombre> vbh-svc@<nombre>` a `deploy/components`.

## Desarrollo local

```bash
cd services/hello
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -e "../../libs/svc_common[test]"
.venv/bin/python -m pytest ../../libs/svc_common/tests
INTERNAL_TOKEN=dev .venv/bin/uvicorn app.main:app --port 8190
curl -H "X-Internal-Token: dev" localhost:8190/health
```

## Despliegue en la Pi

Primera vez:

```bash
git clone <repo> ~/virtual-brain-hub && cd ~/virtual-brain-hub
cp .env.example .env                         # rellena INTERNAL_TOKEN
cp services/hello/.env.example services/hello/.env
./deploy/deploy.sh --all                     # instala units, venvs y arranca todo
```

Después, en cada actualización: `./deploy/deploy.sh` (solo reinstala y reinicia lo que cambió).
