# Privacidad · NoPasarán

> **English summary:** what personal data NoPasarán touches, where it is stored, and what (little) leaves your network. No cloud backend, no telemetry. See [README](README.md).

Este documento explica, sin vueltas, qué datos toca NoPasarán, dónde quedan y
qué sale de tu red. La idea es que puedas confirmarlo vos mismo leyendo el
código (`web/app.py`), no que lo tengas que creer de palabra.

## Todo corre en tu red

NoPasarán no tiene un backend en la nube. Son dos contenedores Docker
(Pi-hole + panel) que corren en tu propia mini PC, dentro de tu LAN. No hay
ningún servidor de "NoPasarán" en internet recibiendo datos: no existe tal
servidor.

## Qué se guarda, y dónde

- **Log de consultas DNS de Pi-hole**: para bloquear anuncios (y para que el
  panel pueda mostrar qué dispositivos entraron a la red), Pi-hole necesita
  ver qué dominio pidió cada IP de tu LAN. Este log queda en
  `data/pihole/etc-pihole/` (bind-mount al disco de tu mini PC), **no sale de
  la máquina**. Vos controlás su nivel de detalle y retención desde el admin
  de Pi-hole (`/admin` → *Settings → Privacy*): podés bajar el nivel de
  privacidad de FTL para anonimizar u ocultar el detalle de clientes/dominios.
  Si lo subís al máximo, la sección "Dispositivos de la red" del panel va a
  tener menos información (es el trade-off entre privacidad y esa función).
- **Pausas activas** (`data/pauses.json`) y **configuración del panel**
  (`data/config.json`): solo guardan qué IP está en pausa y hasta cuándo, y si
  la auto-actualización está prendida. Nada de esto sale de la máquina.
- **Contraseña de Pi-hole** (`.env`, no versionado en Git): vive solo en tu
  mini PC.

## Qué sale de tu red, y por qué

- **`git fetch`/`git pull` hacia GitHub**: para comprobar si hay una versión
  nueva de NoPasarán y, si corresponde, bajarla. Es tráfico normal de Git
  contra el repositorio que vos mismo configuraste; no manda datos de tu red
  ni de tus dispositivos, solo pide el estado de un repositorio.
- **Consultas DNS reenviadas al resolver ascendente**: cuando Pi-hole no
  bloquea un dominio, tiene que preguntarle a algún servidor DNS de internet
  (el que tengas configurado como "upstream" en Pi-hole) para resolverlo. Esto
  pasa con cualquier DNS, filtrado o no. Vos elegís ese resolver desde el
  admin de Pi-hole; si te importa la privacidad de esas consultas, podés usar
  uno que soporte DNS-over-HTTPS/TLS.
- **Chequeo de "¿me está filtrando?" desde tu navegador**: el panel intenta
  cargar un recurso de un dominio de anuncios conocido (`doubleclick.net`)
  para avisarte si tu dispositivo todavía no está usando el filtro (por
  ejemplo, porque el router no lo tiene configurado como DNS). Es un pedido
  de red normal de tu propio navegador, no manda ni guarda ningún dato: solo
  se fija si el pedido pudo conectarse o no.
- **Nada más.** No hay telemetría propia de NoPasarán, no hay analytics, no
  hay llamadas a servidores de terceros más allá de las de arriba.

## Qué NO hace

- No manda el contenido de tu navegación a ningún lado.
- No vende ni comparte datos con nadie (no hay "nadie" del otro lado: es
  software que corre en tu propia máquina).
- No tiene puertas traseras de acceso remoto. El único acceso externo es el
  `git fetch` de arriba, que es de solo lectura salvo que vos apliques una
  actualización.

## Alcance de esta certificación

Esto describe lo que hace **este código**, versionado en este repositorio.
Cualquier fork o modificación queda fuera de esta garantía — por eso importa
el chequeo de versión del panel: te avisa si tu instalación se desvió de lo
que este repo dice que hace.
