# NoPasarán: plug-and-play network ad blocker

**English** | [Español](README.es.md)

[![CI](https://github.com/DanielMino19/nopasaran/actions/workflows/ci.yml/badge.svg)](https://github.com/DanielMino19/nopasaran/actions/workflows/ci.yml)

NoPasarán ("they shall not pass... the ads") is a self-hosted, network-wide ad and tracker
blocker that runs on cheap hardware (a mini PC, Raspberry Pi, Orange Pi, a reflashed TV box).
It wraps [Pi-hole](https://pi-hole.net/) in Docker and adds its own web control panel, so a
non-technical person can install it once, point the router's DNS at it, and manage it from a browser.

## Why

Pi-hole is excellent but assumes you are comfortable with Linux, Docker and networking. I wanted
an appliance a family member could run: one install command, a friendly panel, no command line
afterwards. The panel also solves the practical annoyance of DNS blockers: "this site is broken
for me, let me turn the filter off for a few minutes without disabling it for the whole house".

## Features

- **Network-wide DNS filtering** with Pi-hole, for every device on the LAN, with nothing to install on them.
- **Own control panel** (Flask + a single static HTML page, independent from Pi-hole's admin):
  - status and block statistics;
  - list of the devices on the network (searchable), and pause the filter for **any** of them;
  - **per-device pause** with timers (5 min / 15 min / 1 h / indefinite) that re-enable themselves,
    even if the browser is closed or the host reboots;
  - set a **static IP** and join a **Wi-Fi** network from the browser (Netplan or NetworkManager hosts);
  - **update check and one-click update** from this Git repository, plus an optional auto-update;
  - detects when the current device is not actually using the filter and explains how to fix it.
- **Local domain** `nopasaran.lan`, so you browse by name instead of `IP:port`.
- **Starts on boot** through systemd.

## How it works

```mermaid
flowchart LR
    D[Devices on the LAN] -->|DNS queries| R[Router<br/>DNS = appliance IP]
    R --> P[Pi-hole<br/>Docker container]
    P -->|blocked domain| X[NXDOMAIN / 0.0.0.0]
    P -->|allowed| U[Upstream DNS resolver]
    B[Browser] -->|:8088| W[Control panel<br/>Flask, Docker container]
    W -->|Pi-hole v6 REST API| P
    W -->|docker.sock, git| H[Host: updates, restarts]
    W -->|netplan / nmcli| N[Host network config]
```

**Per-device pause.** Pi-hole groups its clients. NoPasarán creates a group `sin-filtro` ("no filter") with no
blocklists attached. Pausing moves the device's IP into that group; resuming moves it back to the
Default group. Only that device is affected, the rest of the network keeps filtering. Timed pauses
are stored on disk and enforced by a server-side watcher thread, so a forgotten pause can never leave
a device unfiltered forever.

## Privacy and security design

Documented in detail (in Spanish, each file starts with an English summary):

- [`PRIVACIDAD.md`](PRIVACIDAD.md): everything runs on your own LAN, no cloud backend, no telemetry,
  no analytics. The only outbound traffic is `git fetch/pull` to GitHub and normal DNS forwarding to the
  upstream resolver you choose.
- [`SEGURIDAD.md`](SEGURIDAD.md): trust model. The panel has **no login by design** and must stay inside a
  trusted LAN: never expose port 8088 (or Pi-hole's 80/443) to the internet. The panel mounts `docker.sock`,
  `/etc/netplan` and D-Bus and uses `NET_ADMIN`, because it orchestrates containers and network config.
- [`HARDWARE.md`](HARDWARE.md): supported targets and cost, from a Pi Zero 2 W upwards (512 MB RAM is enough).

**Known limit of DNS blocking:** ads served from the same hosts as the content (Instagram, in-app
YouTube) cannot be blocked by DNS alone without breaking the app. This is true of every DNS blocker; the
README.es.md section "Qué bloquea bien, y qué no" explains the browser + uBlock Origin alternative.

## Install

On a fresh Debian 12 / Raspberry Pi OS (any `apt`-based distro works), x86_64 or ARM:

```bash
git clone https://github.com/DanielMino19/nopasaran.git
cd nopasaran
sudo REPO_URL=https://github.com/DanielMino19/nopasaran.git ./install.sh
```

The installer sets up Docker, clones the repo into `/opt/nopasaran`, creates and enables the systemd
unit, starts the containers, registers the local domain and adds a generic tracker blocklist.

`install.sh` generates a random `PIHOLE_PASSWORD` in `.env` (mode 600); `docker compose` refuses to start without one.

Final step: set the appliance's IP as the **DNS server in your router**. Every device then uses the filter.
Giving the appliance a static IP first (panel, "static IP" section) avoids the router pointing at nothing.

| Service | URL |
|---|---|
| Control panel | `http://nopasaran.lan:8088` (or `http://<appliance-ip>:8088`) |
| Pi-hole admin | `http://nopasaran.lan/admin` |

## Project structure

```
nopasaran/
├── docker-compose.yml      # Pi-hole + control panel
├── docker-compose.sim.yml  # override: cap resources to simulate cheap hardware
├── install.sh              # from-scratch installer
├── .env.example            # configuration (copy to .env)
├── systemd/nopasaran.service
├── web/                    # control panel (Flask backend + static frontend)
│   ├── app.py
│   ├── Dockerfile
│   ├── requirements.txt
│   └── static/index.html
├── PRIVACIDAD.md  SEGURIDAD.md  HARDWARE.md   # docs (Spanish)
└── .github/workflows/ci.yml
```

## Tech stack

Python 3.12, Flask, Pi-hole v6 REST API, Docker / Docker Compose, systemd, Bash, Netplan and NetworkManager (`nmcli`).
CI: GitHub Actions with ruff, ShellCheck and `docker compose config` validation.

## Screenshots

<!-- TODO: add images under docs/screenshots/ and reference them here -->

| Screenshot | File |
|---|---|
| Control panel dashboard (status + stats) | `docs/screenshots/dashboard.png` |
| Network devices list with per-device pause | `docs/screenshots/devices.png` |
| Pause timer countdown | `docs/screenshots/pause-timer.png` |
| Static IP / Wi-Fi settings | `docs/screenshots/network-settings.png` |
| Update / auto-update section | `docs/screenshots/updates.png` |
| Pi-hole admin showing blocked queries | `docs/screenshots/pihole-admin.png` |

## License

[MIT](LICENSE)
