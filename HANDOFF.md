# HANDOFF · NoPasarán

Contexto completo para continuar el proyecto en Claude Code. Este documento lo
escribió una sesión previa de Claude (chat) que construyó el proyecto desde
cero. Todo el código ya está en este repo; lo de acá es el mapa mental.

---

## Qué es

**NoPasarán** ("no pasarán... los ads") es un appliance de bloqueo de anuncios
a nivel de red (DNS), pensado para correr en una **mini PC con Debian 12** en la
red de casa. Envuelve **Pi-hole** y le agrega un panel de control propio.

El nombre es un juego entre la consigna histórica "no pasarán" y el hecho de que
los anuncios no pasan el filtro DNS. Dominio local: `nopasaran.lan`.

> Nota: NO corre en Arduino (fue la idea inicial del usuario). Un Arduino es un
> microcontrolador sin SO; no puede correr un servidor DNS. Por eso el destino
> es una mini PC. Este punto ya está zanjado, no reabrirlo.

## Objetivos que pidió el usuario (todos implementados)

1. Pi-hole en la mini PC, bloqueando ads para toda la red. ✅
2. Reproducible, en un repo de Git, **plug and play**. ✅
3. Panel web propio con salida web para configurar. ✅
4. Configurar **IP fija** desde la web. ✅
5. **Chequeo de versiones** contra el repo Git + **botón de actualizar**. ✅
6. **Pausar el adblock solo para el dispositivo** que abre la web, y
   reactivarlo cuando quiera. ✅
7. **Pausa temporal** (5/15/60 min) que **se reactiva sola**. ✅
8. Nombre para la solución + **dominio local** para no usar `IP:puerto`. ✅

## Arquitectura

Dos contenedores Docker, ambos en `network_mode: host` (necesario para que
Pi-hole sirva DNS a la LAN y para que el panel lea la IP real de cada cliente):

- **pihole** — imagen oficial `pihole/pihole:latest` (Pi-hole v6).
- **panel** — Flask propio (`web/`), sirve el panel en el puerto **8088**.

El panel habla con Pi-hole por su **API REST v6** (auth por SID con la
contraseña, endpoints `/api/auth`, `/api/groups`, `/api/clients/{ip}`,
`/api/action/gravity`, `/api/config/...`).

## Estructura del repo

```
.
├── docker-compose.yml       # orquesta pihole + panel
├── install.sh               # instalador desde Debian limpio (idempotente)
├── .env.example             # copiar a .env; PIHOLE_PASSWORD, TZ, PANEL_PORT, LOCAL_DOMAIN
├── .gitignore               # ignora .env, data/, __pycache__, data/pauses.json
├── README.md                # doc de usuario
├── HANDOFF.md               # este archivo
├── systemd/nopasaran.service # arranque automático (usa __INSTALL_DIR__ como placeholder)
└── web/
    ├── app.py               # backend Flask (~455 líneas)
    ├── Dockerfile           # python:3.12-slim + git + iproute2 + docker.io
    ├── requirements.txt     # Flask==3.0.3
    └── static/index.html    # panel completo (HTML+CSS+JS en un archivo, ~515 líneas)
```

Estado de runtime (NO en git): `data/` guarda la config de Pi-hole y
`data/pauses.json` (pausas temporales activas).

## Cómo funciona cada pieza (backend, `web/app.py`)

- **Clase `Pihole`** — cliente mínimo de la API v6. `auth()` obtiene el SID;
  `ensure_group()` crea el grupo `sin-filtro` (sin listas asignadas);
  `set_client_group(ip, [ids])` asigna un cliente a grupos; `client_groups(ip)`
  consulta. Usa `urllib` con contexto SSL sin verificar (Pi-hole usa cert
  autofirmado en HTTPS; acá se apunta a http://127.0.0.1 por host networking).

- **Estado (`/api/status`)** — lista contenedores (`docker ps`) y stats de
  Pi-hole.

- **Pausa por dispositivo** — la IP del cliente sale de `_client_ip()`
  (X-Forwarded-For o remote_addr).
  - `POST /api/device/pause` con `{"minutes": N}` → mete la IP en `sin-filtro`
    y guarda vencimiento en `data/pauses.json`. Sin `minutes` = pausa indefinida.
  - `POST /api/device/resume` → devuelve la IP al grupo 0 (Default, con listas).
  - `GET /api/device` → dice si está en pausa y cuántos segundos quedan.
  - **`_expiry_watcher()`** — hilo daemon que cada 15s revisa `pauses.json` y
    reactiva las pausas vencidas. Es la red de seguridad: reactiva aunque el
    navegador esté cerrado o la mini PC se haya reiniciado. **Clave: no mover
    esta lógica al frontend.**

- **IP fija (`/api/network`)** — genera un YAML de Netplan
  (`/etc/netplan/99-nopasaran.yaml`) y corre `netplan apply`. El serializador
  YAML es casero (`_to_yaml`) para no depender de PyYAML.

- **Actualizaciones** — `GET /api/version` hace `git fetch` y compara HEAD local
  vs remoto (cuenta commits pendientes + muestra los últimos). `POST /api/update`
  hace `git pull --ff-only` + `docker compose up -d --build`.

- **Dominio local** — lo resuelve Pi-hole (dnsmasq). El instalador escribe
  `data/pihole/custom/nopasaran-hosts` con `IP nopasaran.lan` y un
  `99-nopasaran-local.conf` con `addn-hosts=...`. Solo resuelve DESPUÉS de que
  el router use la mini PC como DNS.

## Frontend (`web/static/index.html`)

Un solo archivo. Estética "panel de instrumentos de red": fondo azul-noche,
tipografía monoespaciada (JetBrains Mono) para datos, verde fósforo para estado
OK, naranja para pausa/alerta. Secciones: lifeline con pulso animado + métricas,
tarjeta de pausa por dispositivo (chips 5/15/60/sin límite + cuenta regresiva +
botón reactivar), actualizaciones, IP fija, servicios. Sin frameworks, JS
vanilla con `fetch`. No usa localStorage (el estado de pausa vive en el backend).

## Estado de pruebas

Probado fuera de la mini PC (sin Docker/Pi-hole real):
- Backend arranca, todos los endpoints responden y degradan con error claro
  cuando Pi-hole no está.
- Flujo de pausa temporal validado contra un **stub** que finge la API de
  Pi-hole v6: pausa 5min → remaining baja → reactivar manual → activo.
- Reactivación automática validada forzando un vencimiento: el watcher reactivó
  solo. ✅
- Ambos estados visuales de la tarjeta revisados por screenshot.

**NO probado (requiere hardware):** la conversación real con la API de Pi-hole
v6. La forma de las llamadas se basó en la documentación oficial, pero algún
nombre de campo podría necesitar ajuste. Ver "primeras tareas" abajo.

## Primeras tareas sugeridas en Claude Code

1. **Poner el repo real en GitHub** y reemplazar los placeholders
   `TU_USUARIO/nopasaran.git` en `install.sh` y `README.md`. El botón de
   actualizar depende de que el remoto exista.
2. **Probar contra un Pi-hole v6 real** (levantá `docker compose up` en la mini
   PC o en cualquier host con Docker) y verificá el ciclo pausar/reactivar.
   Confirmá los campos de `PUT /api/clients/{ip}` (la doc marca `groups` y
   `comment`, pero el web UI manda también `client`; ver issue pi-hole/FTL sobre
   esto). Si crea un cliente nuevo en vez de actualizar, ajustar el payload.
3. **Verificar el registro A del dominio local** en la práctica; si `addn-hosts`
   no toma, alternativa: usar la API `/api/config/dns/hosts`.
4. Confirmar que el grupo `sin-filtro` efectivamente queda sin adlists (grupo
   recién creado no tiene listas por defecto, que es lo que queremos).

## Feature propuesta y no empezada

Listar **todos** los dispositivos de la red en el panel y poder
pausar/reactivar cualquiera desde un solo lugar (hoy solo se controla el
dispositivo que abre la web). El usuario aún no confirmó si la quiere.

## Convenciones a respetar

- Comentarios y textos de UI en **español** (el usuario escribe en español, es
  de Argentina; TZ por defecto America/Argentina/Buenos_Aires).
- Sin dependencias pesadas en el backend (solo Flask; el resto stdlib).
- El panel monta `docker.sock`, `/etc/netplan` y usa `NET_ADMIN`: mantenerlo
  dentro de la LAN, nunca exponerlo a internet. No hay auth en el panel todavía
  (posible mejora, el usuario no la pidió).
- `install.sh` debe seguir siendo idempotente (re-ejecutable sin romper nada).

## Suggested skills

- **frontend-design** — si se toca el panel (`web/static/index.html`),
  mantener la dirección estética descrita arriba.
- No hay skills específicas de Docker/Flask; es código estándar.

## Secretos

`.env` (no versionado) contiene `PIHOLE_PASSWORD`. En `.env.example` está como
`changeme`. No hay API keys ni otros secretos en el repo.
