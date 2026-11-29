# Hardware · NoPasarán

> **English summary:** supported hardware targets, real minimum requirements and costs, from a Raspberry Pi Zero 2 W to a mini PC. See [README](README.md).

NoPasarán es 100% Docker: no depende de un sistema operativo ni de una
arquitectura de CPU en particular, más allá de que exista una imagen Docker
para esa plataforma (Pi-hole y `python:3.12-slim` publican imágenes
`amd64`/`arm64`/`armv7`). Eso es lo que permite abaratar el hardware: el
mismo repo corre igual en una PC de escritorio, una mini PC x86 o una
Raspberry Pi.

## Requisitos mínimos reales

Con los límites de recursos usados para simular el hardware barato
(`docker-compose.sim.yml`: 384MB para Pi-hole, 128MB para el panel), el
appliance anda con margen. Como piso:

- **512MB de RAM** (idealmente 1GB para no ajustar tanto).
- **Arquitectura arm64, armv7 o amd64** con Docker disponible.
- Una interfaz de red (ethernet o WiFi) que el appliance pueda administrar.

## Targets evaluados, de más barato a más caro

| Hardware | Precio aprox. | Conectividad | Notas |
|---|---|---|---|
| **Raspberry Pi Zero 2 W** | el más barato del lineup Pi | Solo WiFi | Necesita el path NetworkManager para IP fija + join a WiFi (ver `SEGURIDAD.md`/README). Raspberry Pi OS (Bookworm en adelante) trae NetworkManager por defecto. |
| **Orange Pi Zero 3** | similar o algo más caro, más RAM/CPU | Ethernet + WiFi según modelo | Alternativa si el Zero 2 W está agotado o se necesita más margen de recursos. Requiere Armbian/Debian con Docker. |
| **TV box Android/Apple TV vieja, reflasheada** | reutilización de hardware que ya tenías | Ethernet + WiFi (según el chip) | Hay que reemplazar el sistema operativo por un Debian/Armbian mínimo (la ROM de fábrica no sirve); depende del soporte de la comunidad para ese SoC específico. Variable: no todas las TV box tienen buen soporte de Linux mainline. |
| **Mini PC x86 con Debian 12** | más cara, la que ya probamos acá | Ethernet (y WiFi si el modelo trae) | El target "de referencia": es donde se validó todo el ciclo en esta sesión. |

## Qué cambia según el hardware

- **Solo-WiFi (Pi Zero 2 W)**: el panel necesita el backend NetworkManager
  (no Netplan) para configurar IP fija y unirse a una red WiFi. Ya está
  soportado (`web/app.py`, sección "red / IP fija"); falta la primera prueba
  real en ese hardware específico.
- **Ethernet (mini PC, Orange Pi con puerto ethernet)**: cualquiera de los
  dos backends (Netplan o NetworkManager) funciona; el panel detecta cuál usa
  el host automáticamente.
- **TV box reflasheada**: el paso extra siempre es reemplazar el firmware
  original por un Linux con soporte de Docker; una vez ahí, es el mismo
  `install.sh` que en cualquier Debian.

## Instalación

`install.sh` asume una base **Debian o derivada con `apt`** (Debian,
Raspberry Pi OS, Armbian). No es necesario adaptarlo por arquitectura: los
mismos comandos (`apt-get`, `docker compose`) funcionan igual en amd64 y
arm64; Docker resuelve solo la imagen correcta para cada CPU.
