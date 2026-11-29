#!/usr/bin/env bash
#
# install.sh — Deja el appliance NoPasarán listo desde una Debian recién instalada.
# Uso:
#   sudo ./install.sh
#
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/DanielMino19/nopasaran.git}"
INSTALL_DIR="${INSTALL_DIR:-/opt/nopasaran}"

require_root() {
  if [ "$(id -u)" -ne 0 ]; then
    echo "Ejecutá con sudo: sudo ./install.sh" >&2
    exit 1
  fi
}

echo "==> NoPasarán · instalación"
require_root

echo "==> Instalando dependencias del sistema"
apt-get update
apt-get install -y ca-certificates curl git

# --- Docker (repositorio oficial) --------------------------------------------
if ! command -v docker >/dev/null 2>&1; then
  echo "==> Instalando Docker"
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/debian/gpg \
    -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
https://download.docker.com/linux/debian $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
  systemctl enable --now docker
fi

# --- Código -------------------------------------------------------------------
if [ -d "$INSTALL_DIR/.git" ]; then
  echo "==> Actualizando repositorio existente"
  git -C "$INSTALL_DIR" pull --ff-only
else
  echo "==> Clonando el repositorio en $INSTALL_DIR"
  git clone "$REPO_URL" "$INSTALL_DIR"
fi
cd "$INSTALL_DIR"

# --- Configuración ------------------------------------------------------------
if [ ! -f .env ]; then
  echo "==> Creando .env con una contraseña aleatoria para Pi-hole"
  cp .env.example .env
  pass=$(head -c 18 /dev/urandom | base64 | tr -d '/+=')
  sed -i "s|^PIHOLE_PASSWORD=.*|PIHOLE_PASSWORD=${pass}|" .env
  chmod 600 .env
fi

# --- systemd para arranque automático ----------------------------------------
echo "==> Instalando servicio systemd"
sed "s#__INSTALL_DIR__#$INSTALL_DIR#g" systemd/nopasaran.service \
  > /etc/systemd/system/nopasaran.service
systemctl daemon-reload
systemctl enable nopasaran.service

LOCAL_DOMAIN="${LOCAL_DOMAIN:-nopasaran.lan}"
IP=$(ip route get 1.1.1.1 2>/dev/null | awk '{print $7; exit}')

echo "==> Levantando contenedores"
docker compose up -d --build

# --- Dominio local --------------------------------------------------------
# Se registra vía la API de Pi-hole (config/dns/hosts), no con un archivo de
# dnsmasq: hay que esperar a que Pi-hole esté healthy para poder autenticar.
echo "==> Esperando a que Pi-hole esté listo"
for _ in $(seq 1 30); do
  estado=$(docker inspect --format '{{.State.Health.Status}}' pihole 2>/dev/null || true)
  [ "$estado" = "healthy" ] && break
  sleep 2
done

echo "==> Registrando dominio local ${LOCAL_DOMAIN} -> ${IP}"
PIHOLE_PASSWORD=$(grep -m1 '^PIHOLE_PASSWORD=' .env | cut -d= -f2-)
sid=$(curl -sk -X POST http://127.0.0.1/api/auth \
  -H "Content-Type: application/json" \
  -d "{\"password\":\"${PIHOLE_PASSWORD}\"}" \
  | grep -o '"sid":"[^"]*"' | cut -d'"' -f4)
if [ -n "$sid" ]; then
  registro=$(python3 -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1]))" "${IP} ${LOCAL_DOMAIN}")
  curl -sk -X PUT "http://127.0.0.1/api/config/dns/hosts/${registro}" -H "sid: ${sid}" >/dev/null
else
  echo "    (no se pudo registrar el dominio local todavía; probá desde el panel más tarde)"
fi

# --- Lista de bloqueo extra (rastreo de apps/redes sociales) --------------
# Solo listas de rastreo/publicidad genérica probadas: NO agregamos listas
# que apuntan a dominios compartidos con el contenido real (ej. las que
# "bloquean todo facebook.com" o los CDN de video de YouTube), porque rompen
# la app en vez de sacar solo el anuncio. Los anuncios DENTRO de la app de
# Instagram o YouTube no se pueden bloquear por DNS sin romper la app: ver
# PRIVACIDAD.md / README para la alternativa real (navegador + bloqueador).
if [ -n "$sid" ]; then
  echo "==> Agregando lista de bloqueo de rastreo/publicidad genérica"
  ya_existe=$(curl -sk "http://127.0.0.1/api/lists" -H "sid: ${sid}" | \
    grep -c "anudeepND/blacklist/master/adservers.txt" || true)
  if [ "$ya_existe" -eq 0 ]; then
    curl -sk -X POST "http://127.0.0.1/api/lists?type=block" -H "sid: ${sid}" \
      -H "Content-Type: application/json" -d '{
        "address": "https://raw.githubusercontent.com/anudeepND/blacklist/master/adservers.txt",
        "comment": "NoPasaran: rastreo/publicidad generica (anudeepND)",
        "groups": [0],
        "enabled": true
      }' >/dev/null
    curl -sk -X POST "http://127.0.0.1/api/action/gravity" -H "sid: ${sid}" >/dev/null
  fi
fi
echo ""
echo "======================================================"
echo " NoPasarán está en marcha. ¡No pasarán... los ads!"
echo ""
echo " Panel de control:   http://${LOCAL_DOMAIN}:8088"
echo "        (o por IP)   http://${IP:-<IP>}:8088"
echo " Admin de Pi-hole:   http://${LOCAL_DOMAIN}/admin"
echo ""
echo " Siguiente paso: en tu router, poné ${IP:-esta IP} como"
echo " servidor DNS para que toda la red use el filtro."
echo " (El dominio ${LOCAL_DOMAIN} solo funciona una vez hecho eso.)"
echo "======================================================"
