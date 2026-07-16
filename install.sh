#!/usr/bin/env bash
#
# install.sh — Deja el appliance NoPasarán listo desde una Debian recién instalada.
# Uso:
#   sudo ./install.sh
#
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/TU_USUARIO/nopasaran.git}"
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
  echo "==> Creando .env (editá la contraseña luego)"
  cp .env.example .env
fi

# --- systemd para arranque automático ----------------------------------------
echo "==> Instalando servicio systemd"
sed "s#__INSTALL_DIR__#$INSTALL_DIR#g" systemd/nopasaran.service \
  > /etc/systemd/system/nopasaran.service
systemctl daemon-reload
systemctl enable nopasaran.service

# --- Dominio local ------------------------------------------------------------
LOCAL_DOMAIN="${LOCAL_DOMAIN:-nopasaran.lan}"
IP=$(ip route get 1.1.1.1 2>/dev/null | awk '{print $7; exit}')
echo "==> Registrando dominio local ${LOCAL_DOMAIN} -> ${IP}"
mkdir -p data/pihole/etc-dnsmasq.d data/pihole/custom
# Pi-hole (dnsmasq) resuelve este nombre hacia la propia mini PC.
echo "${IP} ${LOCAL_DOMAIN}" > data/pihole/custom/nopasaran-hosts
cat > data/pihole/etc-dnsmasq.d/99-nopasaran-local.conf <<EOF
addn-hosts=/etc/pihole/custom/nopasaran-hosts
EOF

echo "==> Levantando contenedores"
docker compose up -d --build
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
