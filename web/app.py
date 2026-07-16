#!/usr/bin/env python3
"""Panel de control de NoPasarán · appliance Pi-hole.

Expone una API web para:
  - Ver el estado de los contenedores y de Pi-hole
  - Pausar/reactivar el filtro SOLO para el dispositivo que abre la web
  - Configurar una IP fija (vía Netplan)
  - Comprobar si hay una versión nueva en el repositorio Git
  - Actualizar con un botón (git pull + docker compose up)
"""
import json
import os
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

app = Flask(__name__, static_folder="static", static_url_path="")

REPO_DIR = os.environ.get("REPO_DIR", "/repo")
NETPLAN_FILE = "/etc/netplan/99-nopasaran.yaml"
PANEL_PORT = int(os.environ.get("PANEL_PORT", "8088"))

# --- API de Pi-hole v6 -------------------------------------------------------
PIHOLE_URL = os.environ.get("PIHOLE_URL", "http://127.0.0.1")
PIHOLE_PASSWORD = os.environ.get("PIHOLE_PASSWORD", "")
# Grupo sin listas asignadas: los clientes que caen aquí navegan sin filtro.
UNFILTERED_GROUP = "sin-filtro"

_ssl_ctx = ssl.create_default_context()
_ssl_ctx.check_hostname = False
_ssl_ctx.verify_mode = ssl.CERT_NONE


class Pihole:
    """Cliente mínimo de la API REST de Pi-hole v6 (auth por SID)."""

    def __init__(self):
        self.sid = None

    def _req(self, method, path, body=None, auth=True):
        url = f"{PIHOLE_URL}/api{path}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if auth and self.sid:
            req.add_header("sid", self.sid)
        with urllib.request.urlopen(req, context=_ssl_ctx, timeout=15) as r:
            raw = r.read().decode()
            return json.loads(raw) if raw else {}

    def auth(self):
        """Obtiene un SID de sesión con la contraseña del panel."""
        if self.sid:
            return
        res = self._req(
            "POST", "/auth", {"password": PIHOLE_PASSWORD}, auth=False
        )
        self.sid = res.get("session", {}).get("sid")
        if not self.sid:
            raise RuntimeError("no se pudo autenticar contra Pi-hole")

    def ensure_group(self):
        """Crea el grupo 'sin-filtro' si aún no existe."""
        self.auth()
        try:
            groups = self._req("GET", "/groups").get("groups", [])
            if any(g.get("name") == UNFILTERED_GROUP for g in groups):
                return
            self._req("POST", "/groups", {
                "name": UNFILTERED_GROUP,
                "comment": "NoPasaran: clientes en pausa (sin bloqueo)",
                "enabled": True,
            })
        except urllib.error.HTTPError:
            pass  # ya existe o el server lo rechaza por duplicado

    def group_id(self, name):
        self.auth()
        for g in self._req("GET", "/groups").get("groups", []):
            if g.get("name") == name:
                return g.get("id")
        return None

    def set_client_group(self, ip, group_ids, comment=""):
        """Asigna un cliente (por IP) a una lista de grupos."""
        self.auth()
        # PUT crea o actualiza el cliente identificado por su IP.
        return self._req("PUT", f"/clients/{ip}", {
            "groups": group_ids,
            "comment": comment or "gestionado por NoPasaran",
        })

    def client_groups(self, ip):
        """Grupos actuales de un cliente; [] si no está registrado."""
        self.auth()
        try:
            res = self._req("GET", f"/clients/{ip}")
            clients = res.get("clients", [])
            return clients[0].get("groups", []) if clients else []
        except urllib.error.HTTPError:
            return []

    def add_local_a(self, host, ip):
        """Registro A local: host -> ip (para el dominio .lan)."""
        self.auth()
        rec = f"{ip} {host}"
        return self._req(
            "PUT", f"/config/dns/hosts/{urllib.parse.quote(rec)}"
        )


pihole = Pihole()


def run(cmd, cwd=None, timeout=120):
    """Ejecuta un comando y devuelve (codigo, stdout, stderr)."""
    try:
        p = subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout
        )
        return p.returncode, p.stdout.strip(), p.stderr.strip()
    except subprocess.TimeoutExpired:
        return 124, "", "El comando superó el tiempo de espera"
    except Exception as exc:  # noqa: BLE001
        return 1, "", str(exc)


# ---------------------------------------------------------------- estado

@app.get("/api/status")
def status():
    """Estado general del appliance."""
    _, containers, _ = run(
        ["docker", "ps", "--format", "{{.Names}}\t{{.Status}}"]
    )
    running = {}
    for line in containers.splitlines():
        if "\t" in line:
            name, state = line.split("\t", 1)
            running[name] = state

    # Resumen de bloqueo desde la API de Pi-hole (FTL en localhost:80)
    stats = {}
    code, out, _ = run([
        "docker", "exec", os.environ.get("PIHOLE_CONTAINER", "pihole"),
        "pihole", "-c", "-j",
    ])
    if code == 0 and out:
        try:
            stats = json.loads(out)
        except json.JSONDecodeError:
            stats = {}

    return jsonify({
        "containers": running,
        "pihole_up": "pihole" in running,
        "panel_up": True,
        "stats": stats,
    })


# ------------------------------------------------------------ red / IP fija

@app.get("/api/network")
def network_get():
    """Devuelve la configuración de red actual."""
    _, iface, _ = run(
        ["sh", "-c", "ip route | awk '/default/ {print $5; exit}'"]
    )
    _, ip, _ = run(
        ["sh", "-c",
         f"ip -4 addr show {iface} | awk '/inet / {{print $2; exit}}'"]
    )
    _, gw, _ = run(
        ["sh", "-c", "ip route | awk '/default/ {print $3; exit}'"]
    )
    current = None
    if Path(NETPLAN_FILE).exists():
        current = Path(NETPLAN_FILE).read_text()
    return jsonify({
        "interface": iface,
        "current_ip": ip,
        "gateway": gw,
        "managed_config": current,
    })


@app.post("/api/network")
def network_set():
    """Escribe una IP fija en Netplan y la aplica."""
    data = request.get_json(force=True)
    iface = data["interface"]
    ip_cidr = data["ip_cidr"]        # ej. "192.168.1.10/24"
    gateway = data["gateway"]        # ej. "192.168.1.1"
    dns = data.get("dns", ["127.0.0.1"])

    config = {
        "network": {
            "version": 2,
            "renderer": "networkd",
            "ethernets": {
                iface: {
                    "dhcp4": False,
                    "addresses": [ip_cidr],
                    "routes": [{"to": "default", "via": gateway}],
                    "nameservers": {"addresses": dns},
                }
            },
        }
    }
    # Netplan exige YAML; lo generamos a mano para no depender de librerías.
    yaml_text = _to_yaml(config)
    Path(NETPLAN_FILE).write_text(yaml_text)
    os.chmod(NETPLAN_FILE, 0o600)

    code, out, err = run(["netplan", "apply"], timeout=30)
    return jsonify({
        "ok": code == 0,
        "written": NETPLAN_FILE,
        "config": yaml_text,
        "output": out or err,
    })


def _to_yaml(obj, indent=0):
    """Serializador YAML mínimo para la config de Netplan."""
    pad = "  " * indent
    lines = []
    for key, val in obj.items():
        if isinstance(val, dict):
            lines.append(f"{pad}{key}:")
            lines.append(_to_yaml(val, indent + 1))
        elif isinstance(val, list):
            lines.append(f"{pad}{key}:")
            for item in val:
                if isinstance(item, dict):
                    inner = _to_yaml(item, indent + 2).lstrip()
                    lines.append(f"{pad}  - {inner}")
                else:
                    lines.append(f"{pad}  - {item}")
        else:
            v = "true" if val is True else "false" if val is False else val
            lines.append(f"{pad}{key}: {v}")
    return "\n".join(lines)


# ----------------------------------------------------------- actualizaciones

@app.get("/api/version")
def version():
    """Compara el commit local con el remoto para saber si hay novedades."""
    run(["git", "fetch", "--quiet"], cwd=REPO_DIR)
    _, local, _ = run(["git", "rev-parse", "HEAD"], cwd=REPO_DIR)
    _, remote, _ = run(["git", "rev-parse", "@{u}"], cwd=REPO_DIR)
    _, local_short, _ = run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_DIR)
    _, behind, _ = run(
        ["git", "rev-list", "--count", "HEAD..@{u}"], cwd=REPO_DIR
    )
    _, log, _ = run(
        ["git", "log", "--oneline", "-5", "HEAD..@{u}"], cwd=REPO_DIR
    )
    return jsonify({
        "local": local,
        "local_short": local_short,
        "remote": remote,
        "update_available": bool(local and remote and local != remote),
        "commits_behind": int(behind) if behind.isdigit() else 0,
        "incoming": log.splitlines(),
    })


@app.post("/api/update")
def update():
    """git pull + recrea los contenedores con la versión nueva."""
    code, out, err = run(["git", "pull", "--ff-only"], cwd=REPO_DIR)
    if code != 0:
        return jsonify({"ok": False, "step": "git pull", "output": err or out})

    code, out, err = run(
        ["docker", "compose", "up", "-d", "--build"],
        cwd=REPO_DIR, timeout=600,
    )
    return jsonify({
        "ok": code == 0,
        "step": "docker compose up",
        "output": out or err,
    })


# -------------------------------------------------- pausa por dispositivo

# Pausas temporales activas: { ip: epoch_de_vencimiento }.
# Persistidas en disco para sobrevivir a reinicios del panel.
_pauses_file = Path(os.environ.get("REPO_DIR", "/repo")) / "data" / "pauses.json"
_pauses_lock = threading.Lock()


def _load_pauses():
    try:
        return json.loads(_pauses_file.read_text())
    except Exception:  # noqa: BLE001
        return {}


def _save_pauses(pauses):
    try:
        _pauses_file.parent.mkdir(parents=True, exist_ok=True)
        _pauses_file.write_text(json.dumps(pauses))
    except Exception:  # noqa: BLE001
        pass


def _client_ip():
    """IP real del dispositivo que abre el panel (respeta proxy)."""
    fwd = request.headers.get("X-Forwarded-For", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.remote_addr


def _pause_client(ip, comment):
    pihole.ensure_group()
    gid = pihole.group_id(UNFILTERED_GROUP)
    pihole.set_client_group(ip, [gid], comment=comment)
    _reload_lists()


def _resume_client(ip):
    # Grupo 0 = Default (con todas las listas). Reactiva el bloqueo.
    pihole.set_client_group(ip, [0], comment=f"activo NoPasaran {ip}")
    _reload_lists()


@app.get("/api/device")
def device_status():
    """Dice si el filtro está activo o en pausa para ESTE dispositivo."""
    ip = _client_ip()
    try:
        unfiltered = pihole.group_id(UNFILTERED_GROUP)
        groups = pihole.client_groups(ip)
        paused = unfiltered is not None and groups == [unfiltered]
        with _pauses_lock:
            expires = _load_pauses().get(ip)
        remaining = None
        if paused and expires:
            remaining = max(0, int(expires - time.time()))
        return jsonify({
            "ip": ip, "paused": paused, "ok": True,
            "expires_at": expires, "remaining_seconds": remaining,
        })
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ip": ip, "paused": False, "ok": False,
                        "error": str(exc)})


@app.post("/api/device/pause")
def device_pause():
    """Desactiva el filtro para este dispositivo.

    Cuerpo opcional: {"minutes": 5}. Sin minutos, la pausa es indefinida.
    """
    ip = _client_ip()
    data = request.get_json(silent=True) or {}
    minutes = data.get("minutes")
    try:
        if minutes:
            expires = time.time() + int(minutes) * 60
            _pause_client(ip, f"pausa {minutes}min NoPasaran {ip}")
            with _pauses_lock:
                pauses = _load_pauses()
                pauses[ip] = expires
                _save_pauses(pauses)
            return jsonify({"ok": True, "ip": ip, "paused": True,
                            "expires_at": expires,
                            "remaining_seconds": int(minutes) * 60})
        # Pausa indefinida: sin vencimiento.
        _pause_client(ip, f"pausa NoPasaran {ip}")
        with _pauses_lock:
            pauses = _load_pauses()
            pauses.pop(ip, None)
            _save_pauses(pauses)
        return jsonify({"ok": True, "ip": ip, "paused": True,
                        "expires_at": None, "remaining_seconds": None})
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "ip": ip, "error": str(exc)})


@app.post("/api/device/resume")
def device_resume():
    """Reactiva el filtro para este dispositivo (vuelve al grupo Default)."""
    ip = _client_ip()
    try:
        _resume_client(ip)
        with _pauses_lock:
            pauses = _load_pauses()
            pauses.pop(ip, None)
            _save_pauses(pauses)
        return jsonify({"ok": True, "ip": ip, "paused": False})
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "ip": ip, "error": str(exc)})


def _reload_lists():
    """Aplica los cambios de grupos recargando gravity/DNS."""
    try:
        pihole._req("POST", "/action/gravity")
    except Exception:  # noqa: BLE001
        run(["docker", "exec", os.environ.get("PIHOLE_CONTAINER", "pihole"),
             "pihole", "reloadlists"])


def _expiry_watcher():
    """Hilo de fondo: reactiva el filtro cuando vence una pausa temporal.

    Vive en el servidor, así que la reactivación ocurre aunque el navegador
    esté cerrado. Es la red de seguridad que evita quedar sin filtro para
    siempre por una pausa olvidada.
    """
    while True:
        time.sleep(15)
        now = time.time()
        with _pauses_lock:
            pauses = _load_pauses()
            vencidas = [ip for ip, exp in pauses.items() if exp and exp <= now]
        for ip in vencidas:
            try:
                _resume_client(ip)
            except Exception:  # noqa: BLE001
                continue  # se reintenta en la próxima vuelta
            with _pauses_lock:
                pauses = _load_pauses()
                pauses.pop(ip, None)
                _save_pauses(pauses)


# Arranca el vigilante al importar el módulo (una vez).
threading.Thread(target=_expiry_watcher, daemon=True).start()


# ------------------------------------------------------------------- estático

@app.get("/")
def index():
    return send_from_directory("static", "index.html")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PANEL_PORT)
