# CLAUDE.md

virtual-brain-hub: microservicios sencillos en una Raspberry Pi 4 (1-2 GB RAM), en producción 24/7. Sustituyó a
`virtual-brain`, que ya no se usa ni se toca. Plan y decisiones: `docs/ROADMAP.md` (léelo antes de proponer algo).
README: servicios, scripts y despliegue.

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
- `cd services/demo && .venv/bin/python -m pytest tests` (carga el código de todos: pasarlos al tocar cualquier servicio)

bot: no conoce dominios. Tools con prefijo `<servicio>__<tool>`; prompt = base + fecha/hora + `/prompt-context` de
cada servicio. Un servicio caído se omite y se avisa al LLM. Lógica en `core.py`/`agent.py`, Telegram solo en `main.py`.

tasks-svc: toda tool de escritura nueva necesita una regla en `permissions.authorize` (si no, se rechaza) y,
si devuelve listas, filtrado en `permissions.filter_result`. Config personal no versionada: `users.json`, `prompt_rules.txt`.

todos-svc, finances-svc y archive-svc: cambiar el esquema de la base exige subir `user_version` con su migración y un test de ella.
Todo endpoint nuevo que cambie datos se añade a `ALLOWED_POSTS` en `web/gateway/app/config.py`.

demo (Ajustes > Web > «Ver demostración»): toda función nueva lleva también sus datos inventados en `services/demo/app/seed_*.py`.
Nada real entra ahí: ni claves, ni `.env`, ni direcciones de los servicios; lo que salga fuera se simula.

## Cómo trabajamos

El usuario trabaja desde más de un equipo y no quiere estar pendiente de cuál usó la última vez. Al abrir una
conversación, `scripts/sync.sh` trae solo lo último de GitHub (`.claude/settings.json`) y dice qué ha pasado. Si no
aparece su mensaje `[sync]`, o han pasado horas desde entonces, lanzarlo antes de cambiar nada. Al terminar, no dejar commits
sin subir sin recordárselo: lo que no está en GitHub no llega al otro equipo. No tocar ni incluir en un commit
ficheros sin seguimiento que no sean de este trabajo (decirlo).

1. **Cambiar y probar.** Lo claro se hace directamente; las dudas de verdad se preguntan antes, con una recomendación.
2. **Commit solo cuando el usuario lo pide.** Mensaje en español que explica qué cambia. Directo en `main`.
3. **El push y el despliegue los hace el usuario** (hay contraseñas de por medio). Darle los dos comandos:
   `git push` y `./scripts/push-config.sh <usuario>@<pi> --deploy`. Cuando dice «Listo», seguir con el paso 4.
4. **Comprobar en la Pi** (solo lectura): mismo commit, servicios activos, sin errores en el log, `user_version` y
   `quick_check` de las bases. Después `./scripts/deploy-web.sh <usuario>@<pi>` y ver que sirve el `assets/index-*.js` nuevo.

Si solo cambia `web/spa`, se copia a la Pi con `deploy-web.sh` nada más probarlo, para que el usuario lo vea; luego
commit y push, sin desplegar. La web guarda una copia en cada dispositivo: para ver lo nuevo hay que cerrarla y abrirla.

La Pi: en casa, por su IP local; fuera, por su nombre de Tailscale. La dirección no se escribe en el repo: si no la
sabes, pregúntala. Lo que necesite `sudo` lo ejecuta el usuario.

### Pruebas antes de pedir el commit
- Tests de los servicios tocados y `npm run build` en `web/spa` (sin él no se comprueban los tipos).
- La Pi tiene Python 3.13 y el PC puede tener otro: probar allí los cambios de Python en una carpeta temporal, con una
  copia de la base hecha con `VACUUM INTO`, y borrarla al acabar. Nunca probar contra la base real.
- Cambios visuales: verlos en Chrome con datos inventados (un servidor de pruebas que sirva `web/spa/dist` y reenvíe
  `/api/<servicio>` a servicios locales con una base temporal y `BOT_URL` vacío), a ancho de móvil.

### Límites
- **El repositorio es público.** Nada de claves, `.env`, `users.json`, `prompt_rules.txt`, bases, CSV, nóminas, importes
  reales, nombres o cumpleaños de personas, empresas, IP, wifi ni rutas personales. En los tests, datos inventados.
- No enseñar claves ni tokens. La clave privada de las copias solo la tiene el usuario: no pedirla nunca en el chat.
- **No arrancar el bot en local**: usa el token de producción y Telegram solo admite un proceso.
- `push-config.sh` copia la configuración del equipo a la Pi. Antes de desplegar desde un equipo que lleva tiempo sin
  usarse, comprobar que sus `.env` son iguales que los de la Pi (comparar, sin mostrarlos).
- Copia de la base antes de cambiar datos reales. No reiniciar la Pi ni tocar su red, SSH, cortafuegos o Tailscale sin
  permiso, y menos si el usuario está fuera: un fallo ahí la deja inaccesible.
- Los usuarios que no son el administrador solo ven y editan la lista de la compra, en toda la plataforma.

### Gustos de diseño
- Todo en español y con palabras sencillas; el usuario no quiere tecnicismos en la web ni en las explicaciones.
- Pantallas limpias. Inicio se queda genérico: no añadir tarjetas ni secciones, buscar sitio en las que ya hay.
- Los formularios de alta se despliegan en la propia pantalla, no en ventanas. Lo secundario, plegado o en un menú.
- Colores dentro de la gama fría actual; el rojo, solo para problemas y atrasos.
- La app de gastos se inspira en Monefy, sin copiar su nombre, su logo ni sus iconos.
