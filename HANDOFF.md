# HANDOFF · NoPasarán

> **English summary:** internal project handoff/state notes (architecture, tested behaviours, gotchas found against real Pi-hole v6). Written in Spanish.

Contexto completo para continuar el proyecto en Claude Code. Este documento
lo mantiene cada sesión que trabaja en el repo; es el mapa mental, no el
código (para eso está el código).

---

## Qué es

**NoPasarán** ("no pasarán... los ads") es un appliance de bloqueo de
anuncios a nivel de red (DNS), pensado para correr en hardware barato de la
red de casa: mini PC con Debian, Raspberry Pi Zero 2 W, Orange Pi Zero 3, o
una TV box vieja reflasheada (ver `HARDWARE.md`). Envuelve **Pi-hole** y le
agrega un panel de control propio.

El nombre es un juego entre la consigna histórica "no pasarán" y el hecho de
que los anuncios no pasan el filtro DNS. Dominio local: `nopasaran.lan`.

> Nota: NO corre en Arduino. Un Arduino es un microcontrolador sin SO; no
> puede correr un servidor DNS. Punto zanjado, no reabrir.

## Objetivos del usuario (estado actual)

1. Pi-hole en hardware barato, bloqueando ads para toda la red. ✅ probado
   contra Pi-hole v6 real (no un stub).
2. Reproducible, en un repo de Git, **plug and play**, dockerizado e
   independiente del SO. ✅ (repo real en GitHub: ver sección "Estado del
   repo" más abajo, puede seguir pendiente según la sesión).
3. Panel web propio con salida web para configurar. ✅
4. Configurar **IP fija** (y **unirse a WiFi**) desde la web, en hosts con
   Netplan o NetworkManager. ✅ código y validado (NetworkManager probado
   de punta a punta contra una interfaz `dummy` descartable; WiFi real
   pendiente de hardware con WiFi).
5. **Chequeo de versiones** contra el repo Git + **botón de actualizar** +
   **auto-actualización activable/desactivable**. ✅
6. **Pausar el adblock por dispositivo**, para el propio o para **cualquier
   dispositivo de la red** desde una lista con buscador. ✅
7. **Pausa temporal** (5/15/60 min) que se reactiva sola. ✅ validado con un
   vencimiento real contra Pi-hole v6 (el watcher reactivó solo).
8. Dominio local para no usar `IP:puerto`. ✅ vía API de Pi-hole
   (`/api/config/dns/hosts`), no con archivo `addn-hosts`.
9. Privacidad y seguridad documentadas y honestas. ✅ `PRIVACIDAD.md` /
   `SEGURIDAD.md`.
10. Roadmap de monetización (sin implementar). ✅ `MONETIZACION.md`.

## Arquitectura

Dos contenedores Docker, ambos en `network_mode: host` (necesario para que
Pi-hole sirva DNS a la LAN, para que el panel lea la IP real de cada
cliente, y para que `nmcli`/`netplan` reconfiguren la red real del host):

- **pihole** — imagen oficial `pihole/pihole:latest` (Pi-hole v6).
- **panel** — Flask propio (`web/`), sirve el panel en el puerto **8088**.

El panel habla con Pi-hole por su **API REST v6** (auth por SID, endpoints
`/api/auth`, `/api/groups`, `/api/clients/{ip}`, `/api/network/devices`,
`/api/stats/summary`, `/api/config/dns/hosts`, `/api/action/gravity`).

### Imagen del panel (`web/Dockerfile`)

Instala, **desde el repo oficial de Docker** (no el `docker.io` de Debian,
que en trixie no trae el CLI y de paso arrastraría un dockerd redundante):
`docker-ce-cli` + `docker-compose-plugin` (para `docker ps` y las
actualizaciones), y `netplan.io` + `network-manager` (para IP fija/WiFi en
ambos backends). Esto era un bug real: la imagen original nunca tuvo
`docker`, `netplan` ni `nmcli` instalados, así que "ver contenedores" e "IP
fija" no podían haber funcionado nunca, ni siquiera con Pi-hole real.

## Cómo funciona cada pieza (`web/app.py`)

- **Clase `Pihole`** — cliente mínimo de la API v6. `auth()` obtiene el SID
  y re-autentica solo si el server devuelve 401 (el SID expira). `stats_summary()`
  usa `/api/stats/summary` (el viejo `pihole -c -j` no existe en v6).
  `ensure_group()`/`group_id()`/`set_client_group()`/`client_groups()` para
  el grupo `sin-filtro`. `add_local_a()` para el dominio local.

- **Estado (`/api/status`)** — `docker ps` filtrado a **solo** los
  contenedores de NoPasarán (antes mostraba TODO lo que corre en el host,
  incluido cualquier otro proyecto del usuario — filtrado por
  `PIHOLE_CONTAINER`/`PANEL_CONTAINER`), más stats reales de Pi-hole v6.

- **Pausa por dispositivo propio** (`/api/device*`) y **por cualquier
  dispositivo** (`/api/devices`, `/api/devices/<ip>/pause|resume`) comparten
  la misma lógica (`_do_pause`/`_do_resume`). `/api/devices` cruza
  `/api/network/devices` (dispositivos vistos en la red) con `/api/clients`
  (para saber quién está en el grupo `sin-filtro`) sin hacer N+1 llamados.
  **`_expiry_watcher()`** sigue siendo la red de seguridad que reactiva
  pausas vencidas cada 15s, ahora validada contra Pi-hole real (no un stub).

- **Config (`/api/config`)** — `data/config.json` con el flag `auto_update`.
  **`_auto_update_watcher()`** revisa cada `AUTO_UPDATE_INTERVAL_MIN` (default
  60min) si hay una versión nueva; si `auto_update` está prendido, actualiza
  sola (mismo camino que el botón manual); si está apagado, no hace nada (el
  panel igual va a mostrar "versión nueva" vía `/api/version`, que no
  depende de este flag).

- **Red (`/api/network`)** — detecta el backend real del host
  (`_detect_backend()`: NetworkManager vía `nmcli general status`, si no
  Netplan si hay `/etc/netplan/*.yaml`, si no dhcpcd detectado-pero-no-
  soportado-desde-el-panel). Dos caminos de escritura:
  `_network_set_netplan()` (el original, ahora con el binario instalado de
  verdad) y `_network_set_networkmanager()` (nuevo: `nmcli con mod` +
  `nmcli con up`, con join opcional a WiFi vía `nmcli device wifi connect`
  si el body trae `ssid`/`psk`). Requiere el mount `/var/run/dbus` en
  `docker-compose.yml` para que `nmcli` del contenedor hable con el
  NetworkManager del host.

- **Actualizaciones** — sin cambios de fondo: `git fetch`/`pull --ff-only` +
  `docker compose up -d --build`. Ahora además corre en el hilo de
  auto-actualización, no solo por botón.

- **Dominio local** — vía API (`pihole.add_local_a`, o directo en
  `install.sh` con curl), **no** con el archivo `addn-hosts` que usaba la
  versión anterior (se probó y funciona; el archivo quedó descartado).

## Frontend (`web/static/index.html`)

Se mantiene la estética original (azul-noche, JetBrains Mono, verde
señal/naranja pausa). Secciones nuevas: **"Dispositivos de la red"** (buscador
+ lista con pausar/reactivar por fila), **"Configuración"** (TZ, dominio
local, toggle de auto-actualización). La sección "Dirección IP fija" ahora
muestra el backend detectado y, si es NetworkManager, campos opcionales de
SSID/contraseña WiFi.

## Estado de pruebas (esta sesión)

Probado en esta PC (Docker real, **Pi-hole v6 real**, no un stub, con
límites de recursos simulando hardware barato vía `docker-compose.sim.yml`):

- DNS bloqueando (`doubleclick.net` → `0.0.0.0`) y resolviendo normal
  (`example.com`). ✅
- Ciclo completo de pausa/reactivación contra Pi-hole real, incluida la
  reactivación automática del watcher al vencer un plazo real. ✅
- Grupo `sin-filtro` se crea sin adlists asignadas. ✅
- `PUT /api/clients/{ip}` actualiza el cliente sin duplicarlo. ✅ (la duda
  del handoff anterior sobre este payload quedó resuelta: funciona tal cual
  estaba, sin necesitar el campo `client` extra que manda el web UI oficial).
- Dominio local vía `/api/config/dns/hosts` resuelve correctamente. ✅
- `/api/devices`, `/api/config`, pausa/resume por IP arbitraria. ✅
- Backend NetworkManager: `/api/network` detectó correctamente el backend
  real de esta máquina de desarrollo, y `POST /api/network` aplicó una IP
  fija de verdad, verificado con `ip addr show` — probado de forma segura
  contra una interfaz `dummy` descartable, sin tocar la red real de la PC.

**NO probado (requiere hardware específico):**
- Backend Netplan real con `netplan apply` (esta PC de desarrollo usa
  NetworkManager, no Netplan; el binario ya está instalado y la lógica no
  cambió de la versión anterior, pero no se ejecutó `apply` de verdad).
- Unirse a una red **WiFi** (`nmcli device wifi connect`): esta PC no tiene
  hardware WiFi. Es la tarea pendiente más importante para el Pi Zero 2 W.
- El frontend nuevo no se probó en un navegador real (no hay uno headless en
  esta máquina); sí se verificó que el HTML/JS es válido y que cada
  `id`/endpoint que usa el JS existe y devuelve el shape esperado (probado
  con curl contra el backend real).

## Bugs encontrados probando con un dispositivo real (celular)

Estos aparecieron recién al usar el panel desde un celular de verdad, no
contra `curl`/stubs. Todos arreglados y confirmados:

- **IP fija sin máscara quedaba en `/32`** (un solo host, sin ruta a la
  red): si el body de `/api/network` no trae `/24` en `ip_cidr`, ahora se
  asume `/24` y se avisa en el resultado, en vez de dejar una red rota en
  silencio.
- **Dominio local no se actualizaba al cambiar la IP fija**: la API de
  Pi-hole solo agrega/borra registros de `config/dns/hosts`, no los
  reemplaza. `Pihole.set_local_a()` ahora borra el registro viejo antes de
  agregar el nuevo (ver `network_set()`). Sin este fix, el dominio local
  queda resolviendo a la IP anterior y cualquiera que entre por nombre
  termina "sin conexión".
- **Pausar/reactivar hacía un rebuild de gravity innecesario** (`/action/
  gravity`, lento — reprocesa todas las listas de bloqueo). Se confirmó con
  Pi-hole real que el cambio de grupo del cliente se aplica al instante sin
  eso. Se sacó de `_pause_client()`/`_resume_client()`.
- **TTL de caché asimétrico**: las respuestas bloqueadas duran 2s en caché,
  pero las normales traen el TTL real del dominio (se vio hasta 228s). Por
  eso reactivar el bloqueo tardaba mucho más en notarse en un celular que
  pausarlo. Se agregó la directiva dnsmasq `max-ttl=30` vía
  `config.misc.dnsmasq_lines` (hilo `_ensure_short_ttl`, autoconfigura al
  arrancar el panel, idempotente).
- **Router de ISP con bug de validación**: algunos routers baratos
  (probado con uno genérico tipo ONT/router de fibra, tabs Status/LAN/WLAN/
  Service/Admin, sin pestaña WAN visible) rechazan el campo DNS con
  "Invalid IP address range" aunque la IP esté bien escrita — el bug real
  parece estar en los otros campos DNS2/DNS3 dejados en `0.0.0.0` (la
  validación del router probablemente trata "0" como falsy). Workaround:
  poner la misma IP en los tres campos DNS1/DNS2/DNS3. Documentado en la
  ayuda del panel (botón "Arreglarlo para toda la casa").
- **Instagram/YouTube siguen mostrando anuncios**: esperado, no es un bug.
  Los anuncios viajan en los mismos dominios que el contenido real; bloquear
  esos dominios rompería la app entera. Se documentó en el README la
  alternativa real (navegador + uBlock Origin en vez de la app oficial).
- **Lista de bloqueo extra**: se agregó
  `anudeepND/blacklist/adservers.txt` (rastreo/publicidad genérica,
  verificada segura) vía hilo `_ensure_extra_blocklist` + en `install.sh`.
  **Deliberadamente NO se agregaron** una lista "todo facebook.com" (rompe
  chat/login, no es solo anuncios) ni una lista de "ads de YouTube" que
  bloqueaba subdominios de `googlevideo.com` (el mismo CDN que sirve el
  video real, rompería la reproducción). Revisar cualquier lista nueva
  antes de agregarla — varias de las que circulan para estos dos casos son
  demasiado agresivas.
- **Gotcha de testing, no de producción**: la API de Pi-hole tiene un
  límite de sesiones concurrentes (`webserver.api.max_sessions`, default
  16). Probar a mano con `curl -X POST /api/auth` repetidas veces sin
  reusar el SID agota el límite rápido ("API seats exceeded"). Un
  restart del contenedor **no lo resetea** (las sesiones se persisten). Se
  subió a 64 en `/etc/pihole/pihole.toml` en esta instancia de prueba para
  poder seguir debuggeando. En uso normal (no debuggeando a los gritos con
  curl) esto no debería pasar: el panel reusa un solo SID cacheado por
  proceso y las sesiones expiran solas a los 30min.

## Estado del repo / Fase 0

Listo: repo privado creado en `https://github.com/DanielMino19/nopasaran`,
con `origin` apuntando ahí y `main` con upstream configurado. Placeholders
`TU_USUARIO` ya reemplazados en `install.sh` y `README.md`.

Nota para el futuro: crear el repo requirió que el usuario corriera
`gh auth login` **en su propia terminal** (con el prefijo `!` de Claude
Code no funciona: ese canal tampoco tiene TTY para el flujo de
contraseña/navegador). Si `gh` queda logueado con varias cuentas a la vez,
usar `gh auth status` para confirmar cuál está activa antes de crear/pushear
nada — en esta sesión `gh` cambió de cuenta activa sin que se le pidiera
explícitamente, así que conviene verificar, no asumir.

## Convenciones a respetar

- Comentarios y textos de UI en **español** (Argentina; TZ default
  `America/Argentina/Buenos_Aires`).
- Sin dependencias pesadas en el backend (solo Flask; el resto stdlib).
- Preferir el **cliente oficial de Docker** (`docker-ce-cli` del repo de
  Docker) antes que paquetes de Debian que puedan arrastrar un daemon
  redundante — ya pasó una vez con `docker.io`, cuidado con repetirlo.
- El panel monta `docker.sock`, `/etc/netplan`, `/var/run/dbus` y usa
  `NET_ADMIN`: mantenerlo dentro de la LAN, nunca exponerlo a internet
  (ver `SEGURIDAD.md`). Sin auth en el panel, es una decisión consciente,
  no un olvido.
- `install.sh` debe seguir siendo idempotente.
- Antes de asumir que un endpoint de la API de Pi-hole v6 funciona como dice
  la doc, probarlo con curl contra un Pi-hole real levantado en Docker: esta
  sesión encontró varias diferencias reales entre lo documentado/asumido y
  el comportamiento real (stats, dominio local).

## Suggested skills

- **frontend-design** — si se toca el panel (`web/static/index.html`).
- No hay skills específicas de Docker/Flask; es código estándar.

## Secretos

`.env` (no versionado) contiene `PIHOLE_PASSWORD`. En `.env.example` está
como `changeme`. No hay API keys ni otros secretos en el repo.
