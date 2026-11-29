# Seguridad · NoPasarán

> **English summary:** trust model. The panel has no login by design and must only be reachable from a trusted LAN; never expose it to the internet. See [README](README.md).

## Modelo de confianza: LAN, no internet

El panel (`pihole-panel`, puerto 8088) **no tiene login**. Es una decisión
consciente: se asume que todo el que puede llegar al puerto 8088 ya está
dentro de tu red de confianza (tu WiFi/LAN de casa). Esto es aceptable
**solo** si se respeta una regla:

> **Nunca expongas el puerto 8088 (ni el 80/443 de Pi-hole) a internet.** Ni
> con port-forwarding en el router, ni con un túnel, ni con UPnP. Cualquiera
> que llegue a esos puertos puede pausar el filtro de cualquier dispositivo,
> leer qué dominios visitó cada IP de tu red, reconfigurar la red de la mini
> PC, y disparar una actualización.

Por qué el panel tiene tanto poder: necesita orquestar contenedores
(`docker.sock` montado), reconfigurar la red (`/etc/netplan`, D-Bus de
NetworkManager, capability `NET_ADMIN`), y actualizarse solo (`git`/`docker
compose`). Esas mismas capacidades son las que lo hacen peligroso si queda
expuesto fuera de la LAN.

## Recomendaciones concretas

- Verificá que tu router **no tenga** una regla de port-forwarding hacia la
  IP de la mini PC en los puertos 53, 80, 443 u 8088.
- Si tu router soporta UPnP y no lo necesitás, desactivalo (evita que algún
  dispositivo de la red abra puertos solo).
- Asigná una IP fija a la mini PC (el panel tiene esa función) para que las
  reglas de tu firewall/router no queden apuntando a una IP vieja.
- `install.sh` genera una `PIHOLE_PASSWORD` aleatoria en `.env` (permisos 600)
  y `docker compose` se niega a arrancar si falta.
- Si en algún momento agregás acceso remoto (por ejemplo, para administrar
  NoPasarán fuera de casa), hacelo con una VPN hacia tu LAN (WireGuard,
  Tailscale, etc.), nunca exponiendo el panel directo a internet.

## Qué expone el contenedor del panel, y por qué

| Recurso montado | Para qué | Riesgo si el panel se compromete |
|---|---|---|
| `/var/run/docker.sock` | Ver estado y actualizar contenedores | Control total de Docker en el host |
| `/etc/netplan` | Escribir IP fija (Debian) | Puede romper la red del host |
| `/var/run/dbus` | `nmcli` contra NetworkManager del host (WiFi/IP fija) | Puede reconfigurar red y WiFi del host |
| `cap_add: NET_ADMIN` | Aplicar cambios de red | Igual que el punto anterior |
| `network_mode: host` | Ver la IP real de cada cliente, servir DNS a la LAN | El panel comparte la red del host, sin aislamiento |

Ninguno de estos montajes tiene por qué ser un problema **dentro de tu LAN**;
son un problema serio si el puerto queda accesible desde fuera.

## Qué NO está implementado (a propósito, por ahora)

- **Login en el panel**: no lo pidió el usuario y el modelo de confianza es
  "estás en mi LAN, sos de confianza". Si en algún momento se agrega, debería
  ser opcional (no todos quieren una contraseña más para entrar a su propio
  router de bloqueo de ads).
- **HTTPS en el panel propio**: corre en HTTP plano dentro de la LAN. Pi-hole
  sí expone HTTPS con certificado autofirmado para su propio admin.
- **Rate limiting / bloqueo de fuerza bruta**: no aplica sin login.

## Alcance

Este documento cubre el diseño de NoPasarán tal como está en este
repositorio. No cubre la seguridad del sistema operativo base (Debian /
Raspberry Pi OS) ni la de tu router — mantené ambos actualizados.
