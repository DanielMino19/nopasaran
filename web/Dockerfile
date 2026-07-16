FROM python:3.12-slim

# git para las actualizaciones, iproute2 + netplan.io + network-manager
# (nmcli) para soportar IP fija/WiFi tanto en Debian (netplan) como en
# Raspberry Pi OS (NetworkManager). El contenedor corre en network_mode:
# host, así que estas herramientas reconfiguran la red real de la máquina.
# Docker: SOLO el cliente + plugin compose (sin dockerd) desde el repo oficial;
# el paquete docker.io de Debian no sirve porque en trixie no trae el CLI, y
# de instalarlo arrastraría un daemon Docker completo dentro del contenedor
# (dockerd/containerd/runc), redundante e innecesario para hardware barato.
RUN apt-get update && apt-get install -y --no-install-recommends \
        git \
        iproute2 \
        ca-certificates \
        curl \
        gnupg \
    && install -m 0755 -d /etc/apt/keyrings \
    && curl -fsSL https://download.docker.com/linux/debian/gpg \
        -o /etc/apt/keyrings/docker.asc \
    && chmod a+r /etc/apt/keyrings/docker.asc \
    && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
https://download.docker.com/linux/debian $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
        > /etc/apt/sources.list.d/docker.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
        docker-ce-cli \
        docker-compose-plugin \
        netplan.io \
        network-manager \
    && apt-get purge -y curl gnupg \
    && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .
COPY static ./static

EXPOSE 8088
CMD ["python", "app.py"]
