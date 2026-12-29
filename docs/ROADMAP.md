# virtual-brain-hub: plan (sucesor de Virtual Brain)

> Estado: borrador acordado el 2026-12-19.

## 1. Objetivo

Evolucionar Virtual Brain (bot de Telegram + MeisterTask) hacia una plataforma de servicios pequeños e
independientes, con una web de dashboards como centro de control, que corra 24/7 en la Raspberry Pi de casa.
El primer dominio nuevo será finanzas personales (hoy en `personal-finances-insights`).

Principio rector: **desacoplado tipo microservicios, pero sencillo**. Cambiar un servicio no debe obligar a tocar
los demás.

## 2. Decisiones tomadas

| Aspecto | Decisión |
|---|---|
| Repositorio | **Repo nuevo** (monorepo con servicios aislados). `virtual-brain` queda intacto y en producción hasta la sustitución |
| Granularidad | **Un servicio por dominio**: `tasks-svc`, `finances-svc`. Bot y web son clientes de sus APIs |
| Procesos | Cada pieza es un **servicio systemd** propio |
| Datos | **Una SQLite por servicio**; nadie accede a la base de otro servicio, solo a su API |
| Frontend | **SPA en React + Vite**, compilada fuera de la Pi; la Pi solo sirve estáticos |
| Gateway | **`web-svc`** sirve la SPA, comprueba la contraseña y reenvía `/api/<servicio>/...` |
| Acceso externo | **LAN + Tailscale**, sin abrir puertos |
| Auth web | **Solo contraseña** (sin usuario), detrás de Tailscale |
| Auth interna | Servicios escuchan **solo en 127.0.0.1** y exigen **token interno compartido** en cabecera |
| Tools del LLM | Cada servicio **publica `/tools`**; el bot las descubre al arrancar |
| Jobs programados | **Cada servicio los suyos**; los avisos a Telegram pasan por `bot` → `POST /notify` |
| Migración | **Convivir y sustituir**: el bot nuevo usa otro token de Telegram hasta igualar al actual |
| Despliegue | **`git pull` + `deploy.sh`** en la Pi |
| Hardware | **Raspberry Pi 4 con 1-2 GB**: la memoria es la restricción principal |
| Módulos v1 | Solo **tasks** y **finances** |

## 3. Arquitectura

```
                Tailscale / LAN
                      │
               ┌──────▼──────┐   contraseña, sirve SPA (React build)
               │   web-svc   │   /api/tasks/*    → tasks-svc
               │  :8000      │   /api/finances/* → finances-svc
               └──┬───────┬──┘
     token interno│       │token interno           (todo en 127.0.0.1)
          ┌───────▼──┐  ┌─▼────────────┐
          │tasks-svc │  │ finances-svc │   cada uno: API + /tools + jobs + su SQLite
          │ :8101    │  │ :8102        │
          └───▲──────┘  └──▲───────────┘
              │ tools      │ tools
          ┌───┴────────────┴──┐
Telegram ◄┤        bot        │  OpenAI (texto + Whisper), descubre /tools,
          │  :8100 (/notify)  │  envía avisos que le piden los servicios
          └───────────────────┘
```

## 4. Estructura del repo

```
virtual-brain-hub/
├── services/
│   ├── tasks/          # MeisterTask: API, tools, permisos de proyectos/secciones, snapshots
│   │   ├── app/        # FastAPI
│   │   ├── requirements.txt
│   │   └── tasks.db    # (ignorado en git)
│   └── finances/       # lógica traída de personal-finances-insights
├── bot/                # Telegram + bucle de tool calling genérico
├── web/
│   ├── gateway/        # web-svc (FastAPI): auth por contraseña + proxy + estáticos
│   └── spa/            # React + Vite
├── libs/
│   └── svc_common/     # paquete mínimo compartido: auth interna, formato de errores, contrato /tools
├── deploy/
│   ├── systemd/        # vbh-bot.service, vbh-web.service, vbh-tasks.service, …
│   └── deploy.sh
└── docs/
```

Cada servicio tiene su `requirements.txt` y su venv. `libs/svc_common` es lo único compartido y debe
mantenerse pequeño (si crece, es señal de acoplamiento).

## 5. Contrato común de cada servicio

Todo servicio de dominio expone:

| Endpoint | Uso |
|---|---|
| `GET /health` | Estado, versión, uso de memoria. Lo consume la web |
| `GET /tools` | Lista de tools: esquema OpenAI (descripciones en español) + nivel requerido (`read`/`write`) |
| `POST /tools/{name}` | Ejecuta una tool. Cuerpo: argumentos. Cabecera `X-User-Id` con el ID de Telegram |
| `GET /prompt-context` | Instrucciones del dominio y permisos del usuario para el prompt de sistema del bot |
| `GET/POST /api/...` | Endpoints propios para los dashboards de la SPA |

Reglas:
- Cabecera `X-Internal-Token` obligatoria; se rechaza todo lo demás.
- **Cada servicio aplica sus propios permisos** a partir de `X-User-Id`. Ejemplo: `tasks-svc` hereda la lógica de
  `_validate_tool_access` y `_filter_tool_result` (proyectos/secciones `ro`/`rw`); `finances-svc` tiene su
  propia lista de usuarios permitidos. El bot no sabe nada de dominios.
- Errores en JSON uniforme: `{"error": {"code": "...", "message": "..."}}`.
- Timeouts en todas las llamadas salientes (MeisterTask, Google, etc.).

## 6. Piezas

### bot
- Lee la lista de servicios (URL por servicio) de su `.env`; al arrancar pide `/tools` a cada uno y construye
  el catálogo, con prefijo por servicio (`tasks__create_task`).
- Bucle de tool calling como el actual, pero `_call_tool` se reduce a un `POST` al servicio dueño.
- Oculta las tools de escritura a usuarios sin permiso de escritura (el servicio vuelve a comprobarlo).
- `POST /notify {user_id, text}` para que los servicios manden avisos (resumen diario, alertas).
- Registra cada interacción (usuario, tools usadas, tokens) en su propia SQLite.
- Mantiene OpenAI (modelo y Whisper) salvo que se decida otra cosa.

### tasks-svc
- Traslada `meistertask/*`, los esquemas de `tool_schemas.py`, los permisos de `users.json` y los cachés de
  entidades.
- Job diario a las 06:30: calcula el resumen (lógica de `send_daily_tasks`) y lo envía con `bot /notify`.
- Nuevo: snapshot diario de tareas abiertas/completadas en SQLite para gráficas de productividad.
- Endpoints de dashboard: tareas de hoy, vencidas, completadas por semana.

### finances-svc (construido el 2026-12-20)
- **Decisión:** la base de datos del servicio es la fuente de verdad. Los movimientos se apuntan en la app
  propia (`/dinero`, PWA estilo Monefy) o por Telegram; Monefy y el Google Sheet se abandonan poco a poco.
- SQLite con los movimientos (ID UUID generado por la app, borrado lógico). Sin pandas.
- API: `GET/POST /api/transactions`, `POST /api/transactions/delete`, `POST /api/import/monefy`
  (reimportable, no duplica), `GET /api/summary?month=`, `GET /api/categories`.
- Tools del bot: `get_month_summary`, `list_transactions`, `add_transaction` (escritura).
- Personal: solo los IDs de `FINANCES_USER_IDS` ven las tools y la API.
- La app guarda una copia y una cola de cambios en el móvil: funciona sin conexión y envía al volver.
- Construido además (2026-12-20): apartados, plan con historial (`GET/POST /api/plan`), deudas, bucket list,
  `GET /api/dashboard` y la pestaña **Finanzas** de la web. Los ajustes se editan en la app (menú ⋮).
- Histórico cargado desde el Sheet con `python -m app.import_bundle datos.json` (gastos de Monefy, ingresos
  por fuente, inversión mes a mes, presupuestos, fijos por año y deudas).

#### Diseño acordado para sustituir el Google Sheet (2026-12-20)
Preguntas que debe responder: en qué se va el dinero, si el mes va bien frente a lo previsto, cuánto sobra
y cómo crece el patrimonio. Se revisa más o menos una vez por semana.

- **Tres tipos de movimiento:** gasto, ingreso y **apartado** (destino Ahorro o Inversión). El apartado se
  apunta desde la app como los demás; no cuenta como gasto, pero sí resta de lo que sobra en el mes.
- **Ingresos:** categorías Nómina, Parking y Otros (Data Collector ya no existe). Siempre a mano.
- **Objetivo de apartado:** una cifra vigente para Ahorro y otra para Inversión, que se cambian cuando
  se quiera; cada mes usa la que estaba vigente entonces (cambiarla no reescribe el pasado).
- **Presupuesto por categoría:** igual, uno vigente por categoría con historial. El total es la suma.
- **Gastos fijos:** lista (alquiler, internet, agua, luz, gas…) cuya suma es el presupuesto de Casa.
  El gasto real se apunta a mano cuando se paga. Se elimina el "+540 €" del Sheet.
- **Patrimonio:** total acumulado de Ahorro e Inversión. Se conserva el histórico de inversión
  (del Sheet actual, no de la plantilla compartida); el de ahorro no.
- **Deudas:** aparte de los gastos: acreedor, importe inicial y pagos; queda lo pendiente y el %.
- **Bucket list:** nombre y precio; lo ahorrado sale solo de los ahorros enlazados. Un apartado a Ahorro se puede enlazar a un elemento («Bucket List Link»,
  opcional) y suma en su progreso (2026-12-25). Al crear un ahorro sin enlazar, lo pregunta.
- **Dónde se edita:** presupuestos, fijos, objetivos, deudas y bucket list en la app `/dinero`.
  El dashboard de la web los muestra.
- **Combustible** (gasolina, GLP…) va aparte de Vehículos desde el 2026-12-25; Higiene se retiró y sus gastos
  pasaron a Salud (migración v7, según la nota de cada gasto).

#### Nóminas y renta (construido el 2026-12-23; sin la app `/dinero`)

Registra las nóminas y estima lo que saldrá en la renta: `/finanzas` › **Nóminas y renta**. Código en
`tax_rules.py` (solo cifras, por año), `tax.py` (cálculo puro) y `payroll.py` (previsión, avisos y enlace).

- **Privacidad:** el repo es público. Ni sueldos, ni nóminas, ni empresas entran en git; los tests usan cifras inventadas.
- **Nómina e ingreso son cosas distintas:** la nómina guarda lo que dice el papel (bruto, Seguridad Social e IRPF) y
  `received_cents`, lo que llegó a la cuenta. La diferencia no es un error: si la empresa tiene tarjeta de empleado
  (casilla en su sueldo), es lo gastado con ella.
- **Enlace:** al guardar se elige un ingreso Nómina de ese mes, crear uno o ninguno. Un ingreso puede juntar varias nóminas
  (la última y el finiquito). Enlazar no cambia el ingreso. Después, si cuadraban, editar un lado actualiza el otro (con
  varias nóminas, solo de la nómina al ingreso); si no cuadraban, no se toca nada y sale un aviso.
- **Borrar** el ingreso deja la nómina sin enlace. Borrar la nómina pregunta si también se borra su ingreso.
- **Previsión:** se calcula al consultar y no se guarda. Usa el sueldo vigente por días (meses de 30) y las extras según
  los últimos seis meses. % de IRPF: el fijado a mano, el de la última nómina mensual o el que saldría del sueldo.
- **Estado:** de menos o de más si el resultado previsto pasa de ±100 €.
- **Carga inicial:** `python -m app.import_payslips datos.json` (repetible; el JSON se queda fuera del repo).
- **Comunidad:** la de cada año, en «Mi situación» (Galicia por defecto, Cataluña, Mallorca o Madrid). Otra = otra entrada en `REGIONS`.
- **Limitaciones:** declaración individual. El alquiler, u otras deducciones autonómicas, se ponen ya calculados
  en «Otras deducciones». Un año futuro sin cifras usa las del último cargado y se avisa;
  hay cifras desde 2022, cada año con las suyas;
  uno anterior enseña las nóminas, sin calcular la renta.
- **Pendiente:** apuntar la nómina desde `/dinero`; confirmar en el DOG la rebaja gallega (0,25 puntos en los cuatro primeros
  tramos desde 2026) y la base máxima de cotización de 2027.
- **Cada enero:** añadir el año a `tax_rules.py` con sus fuentes y un caso de prueba. En primavera, comparar con el borrador.

### todos-svc ✅ (construido el 2026-12-20)
Servicio nuevo, personal (solo Adri). Dos cosas:

- **ToDos:** una sola lista de cosas que hay que hacer. Título, nota opcional, etiquetas (0-N,
  reutilizables, creadas al vuelo) y una **etiqueta temporal**: hoy, mañana, próximos 3 días, esta semana,
  este mes o largo plazo. Las cuatro primeras se guardan como **fecha límite** (hoy, hoy+3, domingo,
  último día del mes); si se pasa, el ToDo aparece como **atrasado** hasta que se haga o se cambie.
  Largo plazo no tiene fecha.
- **Objetivos:** cosas que se quieren hacer, no obligatorias. Fecha objetivo, hitos y porcentaje de
  progreso, todo opcional.
- Se apuntan y marcan desde la **web** (sección nueva en el menú) y por **Telegram** (tools del bot).
- El **resumen diario de las 06:30** incluye los ToDos atrasados, los de hoy y los de mañana.
- La bucket list de finanzas sigue aparte.
- Hecho: servicio en el puerto 8103 (`TODOS_USER_IDS`), sección ToDos en el menú de la web, tools
  `list_todos`, `add_todo`, `update_todo`, `list_goals` y `save_goal`, y `/api/digest`, que tasks-svc
  añade al resumen diario si tiene `TODOS_URL`. Si todos-svc falla, el resumen sale sin ToDos.
- Ampliado el 2026-12-21:
  - **Lista de control** opcional en cada ToDo (checks), desde la web y desde el bot.
  - **Un elemento puede ser otro ToDo** (`todo_items.linked_id`). Su título y si está hecho se leen siempre del ToDo, así
    que marcar uno marca el otro. Un solo nivel y cada ToDo en una sola lista. Borrar el enlazado deja un elemento
    normal; quitar el elemento o borrar el que lo contiene deja el ToDo suelto. Completar el que lo contiene no completa
    los enlazados.
  - **Avisos** por Telegram a un día y hora: una vez, cada día, de lunes a viernes, cada semana, cada mes
    o cada año. Opcionalmente ligados a un ToDo, con botón "✅ Hecho" en el propio mensaje (el bot guarda
    la acción del botón y la ejecuta como el usuario, con los mismos permisos). Se crean en la pestaña
    Avisos de la web, desde el menú de un ToDo o por Telegram (`add_reminder`, `list_reminders`,
    `update_reminder`). Las horas se guardan en hora local; si el servicio estuvo parado, se envían al
    volver si no han pasado más de 12 h. (El aviso automático de "ToDo para hoy" se quitó: ahora el aviso es opcional en cada ToDo.)
  - **Fecha concreta**: etiqueta temporal con un día elegido. El ToDo baja de sección según se acerca
    (más allá de este mes se ve en Largo plazo). Hora opcional: crea un aviso ese día a esa hora, que se
    mueve si cambia el día. Desde Avisos, la casilla "Añadir también a ToDos" crea el ToDo con esa fecha.
    Los avisos ya enviados se pueden reactivar con otra fecha.
  - **Avisos urgentes**: casilla "Urgente" (en Avisos y en los ToDos con hora). El aviso se repite cada
    10 min hasta que se confirma con el botón de Telegram (✅ Hecho, o 👀 Visto si es de un ToDo), se marca
    el ToDo como hecho o se confirma en la web; como mucho 12 h (`TODOS_NAG_MINUTES`, `TODOS_NAG_MAX_HOURS`).
  - **Repaso mensual** el día 1 a las 09:00 (`TODOS_REVIEW_DAY`, `TODOS_REVIEW_TIME`): Objetivos abiertos
    y ToDos a largo plazo.

#### ToDos enlazados con Meister ✅ (2026-12-29)
Primer paso para juntar ToDos y Meister, que se conserva sobre todo por el calendario (webcal) que genera.

- **Crear:** «Crear en Meister», en el formulario de ToDo nuevo, en la ficha del ToDo o en su menú, con el último proyecto y sección usados. Se copian título, nota
  y lo pendiente de la lista de control. Día y hora se eligen ahí: se proponen la fecha límite y la hora del aviso de ese día
  (sin fecha límite, las del aviso). Elegir otros no cambia el ToDo, y valen hasta que cambie la fecha o la hora del ToDo. La tarea se asigna al usuario. El ToDo se queda, con el icono de Meister.
- **Al día** (`meister.py`, en el hilo de avisos): cada 30 s se envía lo cambiado en el ToDo (título, nota, fecha, hecho), comparando con
  lo último enviado (`mt_sent`); si falla, se reintenta a los 5 min. Cada 5 min se mira si se ha completado en Meister.
- **Lo que no pasa de Meister al ToDo:** título, nota, fecha ni reabrirla. La lista de control solo se copia al crear.
- **Borrar** el ToDo no toca la tarea; si la tarea desaparece, el ToDo se queda sin enlace.
- **Sin repetidos:** en «Tu día» y en el resumen, una tarea enlazada sale solo como ToDo. En la página Meister sigue saliendo.
- todos-svc habla con tasks-svc (`TASKS_URL`, `/api/linked-tasks`), que aplica los permisos de siempre.
- **Siguientes pasos por hablar:** un webcal propio con los ToDos y una sola lista en la web.

#### Cumpleaños y santos ✅ (2026-12-24; importados desde MeisterTask)
Un tipo de aviso aparte dentro de **ToDos › Avisos**. Sin sección propia ni tarjeta nueva en Inicio.

- **Dónde se ve:** en Avisos, un desplegable cerrado por defecto, separado de los avisos normales, con el
  número de fechas y la próxima. Dentro: el próximo destacado, lista por meses con los días que faltan,
  buscador y botón de añadir. En Inicio, una línea en "Tu día" solo el mismo día.
- **Tipos:** cumpleaños 🎂 y santo ⛪, nada más. Una persona puede tener los dos.
- **Ficha:** nombre, día y mes, edad o año de nacimiento (opcional), aviso con margen e ideas de regalo
  (lista para marcar, con enlaces) y notas (2026-12-28; dónde vive, etc.). Ideas y notas son de la persona, no de
  cada fecha. Las notas no salen en los avisos, y el bot solo las recibe al buscar a alguien por su nombre.
- **Edad y año:** se rellena cualquiera de los dos y el otro se calcula al momento. La edad es la que tiene
  hoy, así que cuenta si ya ha cumplido este año (hace falta el día). Se guarda solo el año, para que la edad
  no caduque. La ficha muestra la edad actual; la lista y el aviso, la que cumple.
- **Avisos por Telegram:**
  - El mismo día a las **00:00**, siempre, con el botón "Ya he felicitado".
  - Si no se pulsa, **un solo** recordatorio a las **18:00**.
  - Con margen, solo en quien se active: 3 días, 1 semana, 2 semanas o 1 mes antes, a las **10:00**. Solo
    recuerda la fecha: sin mencionar regalos ni las ideas apuntadas.
  - Si coinciden varias personas, un solo mensaje con un botón para cada una (hasta 8 por mensaje).
  - Lo que se apunta con la hora ya pasada no se avisa con retraso.
  - El 29 de febrero se avisa el 28 los años que no son bisiestos.
- **Bot:** añadir y cambiar fechas, y preguntar por las próximas (`list_birthdays`, `save_birthday`, `greet_person`).
- **Importación desde MeisterTask:** se leen las tareas de la sección Birthdays y se propone nombre, tipo y
  día (según los emojis; el año de la tarea no es el de nacimiento). Se revisa en la web antes de guardar y
  repetirla no duplica. Las tareas **siguen abiertas en MeisterTask** y, de momento, llegan los dos avisos
  (decisión de Adri): el de la plataforma y el del resumen de las 06:30.
- **Datos:** tablas propias en todos-svc (personas, fechas, ideas), dentro de las copias diarias. Los nombres
  nunca van al repositorio.
- **Orden:** (1) datos, avisos y tests; (2) Avisos, ficha e Inicio; (3) importación y revisión; (4) bot.

**Permisos de la plataforma (decisión del 2026-12-20):** Mery solo debe poder ver y modificar la lista
de la compra; nada más (ni finanzas ni ToDos).

### web-svc + SPA (decidido y construido el 2026-12-19)
- Login con una contraseña (hash en `.env`), sesión en cookie firmada `HttpOnly` que dura **30 días**.
- Proxy `/api/<svc>/*` → servicio, añadiendo el token interno y el ID de Telegram del admin
  (la web consulta como admin). La SPA nunca ve el token.
- **Solo lectura** en la v1: como mucho botones seguros, como "enviar el resumen ahora".
  Excepción: la app de gastos escribe movimientos en `finances-svc` (lista cerrada en `ALLOWED_POSTS`).
- SPA con **React + Vite + Mantine** y tres pantallas:
  - **Estado del sistema:** `/health` de cada servicio (vivo y memoria), temperatura y RAM de la Pi.
  - **Tareas:** de hoy, de la semana y atrasadas, recuento por proyecto y vista previa del resumen diario.
  - **Actividad del bot:** mensajes por día, tools usadas, errores, tokens y **coste estimado en euros**
    (precio por token del modelo configurable en `.env`; es una estimación, no la factura).
- Escucha en el puerto 80 de la Pi (libre desde que se quitó Pi-hole) y se publica con **Tailscale**
  (`tailscale serve`, HTTPS) para entrar desde el móvil fuera de casa, sin abrir puertos del router.

### Ajustes (diseño acordado el 2026-12-22; hecho)

Una página **Ajustes** en la web que al abrirla muestra la lista de apartados (Apariencia, Telegram,
Finanzas, ToDos, Web y Sistema); al tocar uno se entra en su pantalla (`/ajustes/<apartado>`) y dentro se
pasa al siguiente o al anterior deslizando, como ToDos/Objetivos. Los ajustes viven **solo en la web** y valen
para todo: la app de gastos pierde su pestaña Apariencia y conserva Presupuesto, Fijos, Deudas y
Bucket list. **Cada servicio guarda sus ajustes** (tabla de ajustes propia, API para leerlos y
cambiarlos, el `.env` solo da los valores por defecto), así que un cambio vale al momento sin desplegar.
La apariencia sigue en el gateway (`/api/appearance`), porque es solo de la web.

- **Apariencia** (hecho): estilo Índigo y cian o Clásico para la web y la app, colores por sección,
  de la app y de cada categoría.
- **Telegram** (hecho)
  - Hora del resumen diario (la misma todos los días).
  - Bloques del resumen, cada uno activable: ToDos de hoy, ToDos de mañana, ToDos atrasados, tareas de
    MeisterTask y uno nuevo de Finanzas (gastado en el mes frente al presupuesto y las categorías que se pasan).
  - Repaso de Objetivos y ToDos a largo plazo: frecuencia semanal, quincenal, mensual o trimestral,
    y fecha y hora del próximo envío; los siguientes se calculan desde ahí y siempre se ve cuándo llega el próximo.
  - Urgentes: cada cuántos minutos insisten y durante cuántas horas.
- **Finanzas** (hecho; el CSV exportado es idéntico al de Monefy, comprobado con un export real:
  CRLF, cuenta Cash, moneda GBP y coma de miles). Las alertas, la primera vez, dan por
  avisado lo ya alcanzado ese mes.
  - Alertas de presupuesto por Telegram al 80 % y al 100 % (porcentajes editables), por categoría
    con presupuesto y del total; cada aviso una vez al mes.
  - Recordatorio de apuntar gastos, activable: tras N días sin apuntar (por defecto 3), a una hora (21:00).
  - Categorías: elegir qué categoría va en cada casilla del anillo, renombrarlas y ocultarlas
    (casilla vacía; sus movimientos antiguos se siguen viendo).
  - Exportar todos los movimientos en CSV con el **mismo formato que exporta Monefy** (pedir un
    ejemplo al usuario, con datos inventados, antes de implementarlo).
- **ToDos** (hecho)
  - Gestionar etiquetas: renombrar, color, fusionar y borrar.
  - Plazo por defecto de un ToDo nuevo (ahora Hoy).
  - Aviso de Telegram opcional en cada ToDo, con cualquier plazo (día y hora). Ya no se avisa solo al crear uno para hoy.
  - Los hechos se ven **todos**, sin límite de días: sección "Hechos" plegada, agrupada por meses y
    cargando más al bajar.
  - **Buscador de ToDos, Objetivos y Avisos**, como el de Tareas.
- **Web** (hecho): modo claro, oscuro o automático; qué secciones y tarjetas salen en el menú y en Inicio, y en qué orden.
- **Sistema** (hecho): vigilancia de la Pi con aviso por Telegram si un servicio no responde 2 minutos (y
  cuando vuelve), la temperatura pasa de un umbral (75 °C), el disco pasa del 90 % o la memoria se
  queda corta, o el gasto de OpenAI del mes pasa de una cifra. Umbrales editables.
- **Pendiente de hablar** al terminar Ajustes: copias de las bases de datos y seguridad.

### Copias de seguridad (plan acordado y construido el 2026-12-22)

Todo vive en la SD de la Pi (sin disco USB) y finanzas y ToDos solo existen ahí. Ojo: las BD están en
modo WAL (el `.db` ocupa 4 KB y lo reciente está en `-wal`), así que se copian con la copia nativa de
SQLite, nunca con `cp`. Una copia ronda los 100 KB (BD ~70 KB + logs ~25 KB, comprimidos).

- **Qué entra:** las BD (finanzas, ToDos, bot), los ajustes en JSON (apariencia, vigilancia, resumen
  diario), los secretos (`.env`, `users.json`, `prompt_rules.txt`) y los logs de systemd de la
  plataforma de los últimos 7 días. Cada BD pasa `integrity_check` antes de dar la copia por buena.
- **Cifrado:** con `age`. La Pi solo tiene la clave pública (cifra); la privada la genero en el PC, se
  la enseño al usuario en un fichero que abre él, la guarda en su gestor de contraseñas y la borro.
- **Cuándo:** cada día a una hora editable en Ajustes > Sistema (empieza a las 03:30); antes de cada
  despliegue (`deploy.sh`; desde el 2026-12-23 también va al canal, con la misma rotación), y con un botón «Copia ahora» en Ajustes > Sistema (con
  opción de mandarla también al canal).
- **En la Pi:** todas las de las últimas 48 horas (así un segundo despliegue el mismo día no borra la copia
  previa al primero) y, de antes, 7 diarias, 4 semanales y 12 mensuales.
- **Fuera de la Pi:** un canal privado de Telegram con el bot actual como administrador. Cada día se
  sube la copia y se borra la del día anterior salvo si era la del domingo o la del día 1 (el bot solo
  puede borrar mensajes de menos de 48 h). El canal tiene la de hoy más las semanales y mensuales:
  ~6-7 MB al año, sin límites que vigilar (50 MB por fichero). Cada mensaje lleva fecha, tamaño y
  cuántos movimientos, ToDos y avisos contiene.
- **Control:** la vigilancia avisa en el chat normal si una copia falla o la última tiene más de 26 h;
  Ajustes > Sistema muestra la última copia, su tamaño, las copias de la Pi y si llegó al canal.
- **Restaurar:** `scripts/restore.sh` desde el PC con la clave privada (nunca toca la Pi): descifra,
  para los servicios, aparta lo que había, pone la copia (todo o una pieza, p. ej. solo finanzas) y
  arranca. Un test hace copia y restauración de verdad.
- **Si muere la SD:** `docs/RECOVERY.md` paso a paso (sistema, clonar, push-config, restaurar), probada
  una vez en seco. La imagen completa de la SD (~2-3 GB comprimida, no cabe en Telegram) irá a
  OneDrive: decidido el 2026-12-22, ver «Imagen de la SD».
- **Limpieza:** tras la primera copia buena (en la Pi y en el canal) se borran los
  `finances-before-*.db` de migraciones, confirmándolo antes.
- **Pieza:** un servicio nuevo `backups-svc` (puerto 8104, mismo patrón que el resto: API de estado,
  ajustes y «copia ahora», programador propio) y un endpoint del bot para mandar ficheros al canal.

### ToDos a medias, avisos urgentes y gastos por repartir (construido el 2026-12-24)
- **ToDo a medias:** el formulario de alta se guarda en el dispositivo (`localStorage`) mientras se escribe, no en la
  Pi: así no aparecen ToDos incompletos en la lista. Cerrar lo conserva; Descartar lo borra.
- **Avisos urgentes:** los mensajes de un aviso comparten `group`; al completarlo o marcarlo como visto, el bot borra
  las repeticiones y deja el pulsado (o el último, si se completa desde la web). Telegram solo deja borrar 48 h.
- **Aplazar** (2026-12-25): todos los avisos llevan «💤 Aplazar», que cambia los botones del mensaje por 30 min, 1 hora,
  3 horas o mañana a las 9:00; por mensaje vale cualquier hora (`snooze_reminder`). Se guarda en `reminders.snooze_at`: deja de insistir y
  vuelve entero a esa hora (un urgente, insistiendo otra vez), aunque la Pi haya estado apagada. No mueve la serie de los
  que se repiten; si el siguiente llega antes, lo sustituye. El mensaje aplazado se borra al completar el aviso.
- **Gastos por repartir** (`split_pending`): se marcan donde se elige la deuda y cuentan con el importe que tengan. La
  app enseña cuántos quedan y hay un mensaje semanal (domingo a las 20:00, en Ajustes › Finanzas).

### Reinicios de la Pi (construido el 2026-12-24)
El gateway (`boots.py`) compara el identificador de arranque de Linux con el guardado en `boots.json`. Al
cerrarse deja una marca; si al arrancar falta, la Pi se apagó de golpe (corte de luz, cargador o bloqueo: no se
distinguen). Avisa por Telegram al volver, cuando la hora está sincronizada (la Pi no tiene reloj con pila), y
Sistema muestra el recuento (30 días y total) y los últimos. Se desactiva en Ajustes › Sistema. No puede avisar durante el corte.

### Imagen de la SD (acordada y construida el 2026-12-22)
- A demanda, sin calendario: una basta, y se repite tras un cambio grande en la Pi. Los datos van en la copia diaria.
- Botón en Ajustes > Copias de seguridad → `backups-svc` crea `~/vbh-sdimage/request` → `vbh-sdimage.path` lanza
  `/usr/local/sbin/vbh-sdimage` como root (fichero de root, sin parámetros). El cifrado lo hace el usuario.
- Imagen nueva con las mismas particiones e identificadores y solo lo ocupado, no los 60 GB de la tarjeta.
- El PC la recoge (`scripts/sd-image.sh`, tarea de Windows cada 30 min), comprueba la huella y la deja en OneDrive; la
  anterior pasa al PC. La Pi no tiene acceso a la cuenta de Microsoft: rclone pide permiso sobre todo OneDrive.

### Demostración (acordada y construida el 2026-12-26)
- **Para qué:** enseñar la web en los propios dispositivos, con todas las funciones y ningún dato real. Sin enlace público.
- **Cómo:** `services/demo` carga el código real de los servicios con bases temporales, así que cada mejora aparece sola. Se
  descartó simular la API en el navegador (habría que rehacerla con cada cambio).
- **Entrada y salida:** desde Ajustes > Web; al entrar se cierra la sesión de verdad y al salir se pide la contraseña. Etiqueta
  tenue siempre visible. Se puede tocar todo y se reinicia en cada entrada. Si dos dispositivos la usan a la vez, comparten
  los datos, y al entrar uno se reinicia para los dos.
- **Aislamiento:** cookie con firma propia, comprobada antes que ninguna ruta; proceso sin claves, sin salida a internet y sin
  acceso a los `.env` ni a las bases (unit systemd). El dispositivo borra sus copias locales al entrar y al salir, y no deja
  entrar con gastos sin enviar.
- **Bot:** solo su pantalla, con actividad y consumo inventados.

### Archivo (acordado y construido el 2026-12-29; primera parte)
- **Para qué:** tener a mano lo que se quiere hacer y recordar lo hecho: restaurantes, pelis y series, libros, recetas, viajes y
  planes. ToDos es lo que hay que hacer; Archivo, lo que se quiere guardar. Sobre todo desde la web.
- **Pieza:** `services/archive` (puerto 8106). Todas las fichas son iguales (nombre, notas, etiquetas, pendiente o hecha) y cada
  colección añade sus campos, que se crean y se cambian en Ajustes > Archivo. Solo el nombre es obligatorio.
- **Veces:** cada visita puede llevar día, nota del 1 al 10, con quién y comentario; todo opcional.
- **Viajes:** una colección puede agrupar fichas de otras. El equipaje se marca en la ficha y se copia de otro viaje.
- **Sin fotos** (engordan las copias) y sin tarjeta en Inicio.
- **Siguiente:** ingredientes a la lista de la compra, pasar una ficha a ToDo, ver en Personas lo hecho con cada una y tools del bot.

## 7. Restricciones por Pi 4 con 1-2 GB

- Cada proceso FastAPI/uvicorn consume unos 40-70 MB; con pandas, `finances-svc` puede pasar de 150 MB.
  Presupuesto orientativo para la v1 (4 procesos): ~350-450 MB.
- uvicorn con **1 worker** por servicio. Sin Docker ni Postgres.
- **No compilar la SPA en la Pi** (Node + Vite con 1 GB es lento y puede quedarse sin memoria). Se compila en
  el PC; ver despliegue.
- Valorar sustituir pandas por consultas SQL sobre SQLite en `finances-svc` si la memoria aprieta.
- Activar zram/swap pequeño como red de seguridad y vigilar con `/health`.
- Limitar memoria en systemd (`MemoryMax=`) para que un servicio no tumbe al bot.

## 8. Despliegue

1. En el PC (Node en WSL): un script compila la SPA (`npm run build` en `web/spa`) y copia `dist/` a la Pi
   con `rsync`, como `push-config.sh`. `dist/` no entra en git.
2. En la Pi, `deploy/deploy.sh`: `git pull`, descarga dependencias solo de los servicios cuyo `requirements.txt`
   cambió, coloca el build de la SPA y reinicia solo los servicios systemd afectados.
3. Copia de seguridad diaria de todas las SQLite (`sqlite3 .backup`) fuera de la tarjeta SD.

## 9. Pendiente de decidir

- **Fuente de verdad de finanzas** (Google Sheets, Monefy, registro por Telegram, SQLite): se analizará
  aparte para optimizar el sistema actual antes de migrarlo.
- Enrutado de tools cuando crezca el catálogo (clasificar primero el mensaje por servicio).
- Si `users.json` (IDs reales) se queda fuera de git en el nuevo repo: recomendado sí, con `users.example.json`.

## 10. Fases

| Fase | Contenido | Hecho cuando |
|---|---|---|
| **0. Esqueleto** ✅ | Crear repo, `libs/svc_common`, plantilla de servicio con `/health` y `/tools`, units systemd, `deploy.sh` | Un servicio "hola" desplegado en la Pi junto al virtual-brain actual |
| **1. tasks-svc + bot nuevo** ✅ | Portar MeisterTask y permisos a `tasks-svc`; bot genérico que descubre tools; `/notify`; resumen diario | El bot nuevo (token de pruebas) hace todo lo que hace el actual |
| **2. Sustitución** 🟡 (en producción desde el 2026-12-19; archivar el viejo el 26) | Cambiar el token de producción al bot nuevo (`scripts/switch-bot.sh`), parar virtual-brain y archivarlo | Una semana sin incidencias |
| **3. Web** ✅ (2026-12-19) | `web-svc` con contraseña y proxy; SPA con inicio (salud de servicios) y dashboard de tareas | Acceso desde el móvil por Tailscale |
| **4. finances-svc** ✅ | Servicio, app de gastos sincronizada, tools del bot, ajustes y pestaña Finanzas (2026-12-20) | Dashboard de finanzas en la web y preguntas por Telegram |
| **5+** | Escritura de gastos por Telegram, alertas, informe semanal, nuevos módulos (sistema, hábitos…) | — |

### Cambios del 23/12/2026
- **Inicio**: Ajustes, siempre la última tarjeta. La que queda sola en su fila ocupa todo el ancho y es más baja (CSS, se recoloca sola).
- **ToDos**: la lista de control se ordena arrastrando; filtro por varias etiquetas (solo los que las tienen todas); cuándo se creó, se modificó y se completó, al abrirlo; en los hechos, el día en que se completó.
- **ToDos**: la lista de control se guarda al momento al editar; filtro "Sin etiqueta"; aviso opcional con cualquier plazo (`remind_time`, `remind_date`, `remind_off`).
- **Sistema**: gráfica de la conexión. `web/gateway/app/network.py` hace 5 pings por minuto a internet y al router, guarda 90 días en `network.db` (fuera de git y de las copias) y separa los cortes de la wifi de los de la operadora.
- **Gastos**: un gasto se enlaza a una deuda (`transactions.debt_id`, `debt_payments.txn_id`); el servicio mantiene el pago igual que el gasto. Al enlazar se aprovecha un pago a mano del mismo importe a 3 días como mucho. Sugerencias de nota con el historial, en local.
