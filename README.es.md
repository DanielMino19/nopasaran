[English](README.md) | **Español**

# NoPasarán · bloqueador de anuncios de red

Bloqueador de anuncios a nivel de red (DNS) empaquetado para que sea
**plug and play** sobre hardware barato (mini PC, Raspberry Pi Zero 2 W,
Orange Pi, TV box reflasheada — ver `HARDWARE.md`). Incluye:

- **Pi-hole** en Docker, filtrando DNS para toda la red.
- **Panel de control propio** (aparte del admin de Pi-hole) para:
  - ver el estado y las estadísticas de bloqueo,
  - **listar los dispositivos de la red** (con buscador) y ver/pausar el
    filtro de cualquiera de ellos, no solo el propio,
  - **pausar el filtro solo para tu dispositivo** y reactivarlo cuando quieras
    (el resto de la red sigue protegida),
  - configurar una **IP fija** (y unirse a una red **WiFi**) desde el
    navegador — funciona tanto en hosts con Netplan (Debian) como con
    NetworkManager (Raspberry Pi OS y similares),
  - **comprobar si hay una versión nueva** en este repositorio de Git,
  - **actualizar con un botón**, o dejar la **actualización automática**
    prendida/apagada desde la sección de Configuración,
  - ver zona horaria, dominio local y estado general desde Configuración.
- **Dominio local** `nopasaran.lan`: entrás por nombre, no por `IP:puerto`.
- **Arranque automático** con systemd.

Ver también: [`PRIVACIDAD.md`](PRIVACIDAD.md) (qué datos toca y qué sale de tu
red), [`SEGURIDAD.md`](SEGURIDAD.md) (modelo de confianza y qué no exponer a
internet), [`HARDWARE.md`](HARDWARE.md) (targets soportados y costos).

## Pausa por dispositivo — cómo funciona

Pi-hole agrupa a los clientes. NoPasarán crea un grupo `sin-filtro` sin
listas de bloqueo asignadas. Cuando pausás, tu IP entra a ese grupo y navegás
sin bloqueo; al reactivar, tu IP vuelve al grupo Default (con todas las
listas). Solo afecta al dispositivo desde el que abriste el panel: los demás
equipos de la red siguen filtrando anuncios.

Podés pausar **por 5 minutos, 15 minutos, 1 hora, o sin límite**. Las pausas
con tiempo **se reactivan solas** al vencer, con una cuenta regresiva en el
panel. El temporizador vive en el servidor (no en el navegador) y se guarda en
disco, así que la reactivación ocurre aunque cierres la pestaña o se reinicie
la mini PC: nunca te quedás sin filtro por una pausa olvidada. También podés
cortar antes con **Reactivar ahora**.

## Requisitos

- x86_64 o ARM64/ARMv7 con **Debian 12** o **Raspberry Pi OS** recién
  instalado (cualquier distro basada en `apt` sirve). Ver `HARDWARE.md` para
  los targets evaluados, del más barato al más caro.
- Acceso a internet y a la red local.
- 512MB de RAM alcanzan (1GB da más margen). Ver `docker-compose.sim.yml`
  para los límites usados al simular hardware acotado.

> ⚠️ **Esto no corre en un Arduino.** Un Arduino es un microcontrolador sin
> sistema operativo; no puede ejecutar un servidor DNS. El hardware de
> `HARDWARE.md` sí puede.

## Instalación

En el equipo, con Debian/Raspberry Pi OS ya instalado:

```bash
git clone https://github.com/DanielMino19/nopasaran.git
cd nopasaran
sudo REPO_URL=https://github.com/DanielMino19/nopasaran.git ./install.sh
```

El instalador pone Docker, clona el repo en `/opt/nopasaran`,
crea el servicio systemd y levanta todo. Al terminar te muestra las URLs.

## Uso

| Servicio | URL |
|----------|-----|
| Panel de control | `http://nopasaran.lan:8088` |
| Admin de Pi-hole | `http://nopasaran.lan/admin` |

> El dominio `nopasaran.lan` solo resuelve **después** de poner la mini PC
> como DNS del router (paso siguiente). Antes de eso, entrá por
> `http://IP_DE_LA_MINIPC:8088`.

### Paso final: apuntar la red al filtro

En la configuración de tu **router**, poné la IP de la mini PC como
**servidor DNS**. A partir de ahí, todos los dispositivos de la red usan
el filtro sin configurar nada en cada uno.

Consejo: asigná primero una IP fija a la mini PC (desde el panel, sección
*Dirección IP fija*), así el DNS del router nunca apunta al vacío.

## Qué bloquea bien, y qué no (Instagram, YouTube)

NoPasarán filtra por **DNS**: bloquea el nombre del servidor que sirve el
anuncio antes de que el dispositivo se conecte. Esto anda muy bien para la
mayoría de las webs y apps, y para todo el rastreo/analítica de fondo (que
es la mayor parte de lo que se bloquea).

Tiene un límite real, el mismo que tiene **cualquier** bloqueador de red
(no es algo particular de NoPasarán): **Instagram y YouTube no se pueden
dejar 100% sin anuncios solo con esto.**

- **Instagram/Facebook**: el anuncio viaja mezclado con el contenido normal
  de la app, en los mismos servidores. Bloquear esos servidores rompería
  la app entera (fotos, chat, todo), no solo el anuncio.
- **YouTube**: Google mueve a propósito los anuncios del video a la misma
  infraestructura que el video en sí, para esquivar justamente este tipo de
  bloqueo. Un filtro de red puede frenar bastante rastreo alrededor, pero no
  el anuncio insertado en el video de la app oficial.

**La forma real de no ver anuncios ahí** es la misma que ya usás en la
computadora: un **navegador con bloqueador de anuncios instalado**, en vez
de la app oficial.

- **Android**: instalá **Firefox** (soporta extensiones completas) o
  **Kiwi Browser** (Chromium, soporta extensiones de Chrome), agregale
  **uBlock Origin**, y entrá a `instagram.com` o `m.youtube.com` desde ahí
  en vez de abrir la app.
- **iPhone**: Safari admite "bloqueadores de contenido" (buscá alguno gratis
  en la App Store, ej. AdGuard para Safari). Funciona mejor que nada, pero
  es más limitado que en Android — las apps oficiales de Instagram/YouTube
  siguen sin poder bloquearse ahí tampoco.

## Actualizaciones

El panel compara el commit local con el del repositorio remoto. Cuando
publiques cambios nuevos en Git, aparece el aviso y el botón **Actualizar
ahora** hace `git pull` y recrea los contenedores. También podés forzarlo:

```bash
cd /opt/nopasaran && git pull && docker compose up -d --build
```

## Estructura

```
nopasaran/
├── docker-compose.yml      # Pi-hole + panel
├── docker-compose.sim.yml  # override: acota recursos para simular hardware barato
├── install.sh              # instalador desde cero
├── .env.example            # config (copiar a .env)
├── PRIVACIDAD.md
├── SEGURIDAD.md
├── HARDWARE.md
├── systemd/nopasaran.service
└── web/                    # panel de control (Flask + estático)
    ├── app.py
    ├── Dockerfile
    ├── requirements.txt
    └── static/index.html
```

## Notas de seguridad

- `install.sh` genera una `PIHOLE_PASSWORD` aleatoria en `.env` (permisos 600); `docker compose` no arranca sin ella.
- El panel monta `docker.sock`, `/etc/netplan`, `/var/run/dbus` (para
  NetworkManager) y usa `NET_ADMIN` porque necesita orquestar contenedores y
  reconfigurar la red. Mantenelo dentro de tu LAN; no lo expongas a internet.
  Detalle completo en [`SEGURIDAD.md`](SEGURIDAD.md).
