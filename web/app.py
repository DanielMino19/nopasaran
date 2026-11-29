#!/usr/bin/env python3
"""Panel de control de NoPasarán · appliance Pi-hole.

Expone una API web para:
  - Ver el estado de los contenedores y de Pi-hole
  - Pausar/reactivar el filtro SOLO para el dispositivo que abre la web
  - Configurar una IP fija (vía Netplan)
  - Comprobar si hay una versión nueva en el repositorio Git
  - Actualizar con un botón (git pull + docker compose up)
"""
import ipaddress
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
LOCAL_DOMAIN = os.environ.get("LOCAL_DOMAIN", "nopasaran.lan")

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

    def _req(self, method, path, body=None, auth=True, _retry=True):
        url = f"{PIHOLE_URL}/api{path}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if auth and self.sid:
            req.add_header("sid", self.sid)
        try:
            with urllib.request.urlopen(req, context=_ssl_ctx, timeout=15) as r:
                raw = r.read().decode()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            # El SID vive del lado de Pi-hole y expira; si nos rechaza,
            # reautenticamos una vez antes de darnos por vencidos.
            if auth and exc.code == 401 and _retry:
                self.sid = None
                self.auth()
                return self._req(method, path, body, auth=auth, _retry=False)
            raise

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

    def stats_summary(self):
        self.auth()
        return self._req("GET", "/stats/summary")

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

    def set_local_a(self, host, ip):
        """Registro A local: host -> ip (para el dominio .lan).

        La API de Pi-hole solo permite agregar/borrar registros individuales,
        no "reemplazar" uno existente: si la IP cambió (ej. al configurar una
        IP fija nueva) y no se borra el registro viejo, el dominio local
        queda resolviendo a las DOS direcciones (la vieja y la nueva), y
        cualquiera puede terminar conectándose a la que ya no existe.
        """
        self.auth()
        target = f"{ip} {host}"
        try:
            hosts = self._req("GET", "/config/dns/hosts") \
                .get("config", {}).get("dns", {}).get("hosts", [])
        except Exception:  # noqa: BLE001
            hosts = []
        already_set = target in hosts
        for entry in hosts:
            if entry.endswith(f" {host}") and entry != target:
                self._req(
                    "DELETE", f"/config/dns/hosts/{urllib.parse.quote(entry)}"
                )
        if already_set:
            return {"already_set": True}
        return self._req("PUT", f"/config/dns/hosts/{urllib.parse.quote(target)}")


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

PIHOLE_CONTAINER = os.environ.get("PIHOLE_CONTAINER", "pihole")
PANEL_CONTAINER = os.environ.get("PANEL_CONTAINER", "pihole-panel")


@app.get("/api/status")
def status():
    """Estado general del appliance."""
    # docker.sock es del host: docker ps ve TODO lo que corre en la máquina,
    # no solo lo nuestro. Nos quedamos solo con los contenedores de NoPasarán.
    _, out, _ = run(["docker", "ps", "--format", "{{.Names}}\t{{.Status}}"])
    ours = {PIHOLE_CONTAINER, PANEL_CONTAINER}
    running = {}
    for line in out.splitlines():
        if "\t" in line:
            name, state = line.split("\t", 1)
            if name in ours:
                running[name] = state

    # Resumen de bloqueo vía API v6 (el viejo "pihole -c -j" no existe en v6).
    stats = {}
    try:
        summary = pihole.stats_summary().get("queries", {})
        stats = {
            "dns_queries_today": summary.get("total"),
            "ads_blocked_today": summary.get("blocked"),
            "ads_percentage_today": summary.get("percent_blocked"),
        }
    except Exception:  # noqa: BLE001
        stats = {}

    return jsonify({
        "containers": running,
        "pihole_up": PIHOLE_CONTAINER in running,
        "panel_up": True,
        "stats": stats,
    })


# ------------------------------------------------------------ red / IP fija
#
# El host puede manejar la red con Netplan (Debian) o con NetworkManager
# (Raspberry Pi OS y otros; también el único camino con soporte WiFi acá).
# El contenedor corre en network_mode: host, así que estas herramientas
# reconfiguran la red real de la máquina, no la del contenedor.

def _detect_backend():
    """Qué gestor de red maneja esta máquina."""
    code, out, _ = run(
        ["nmcli", "-t", "-f", "RUNNING", "general", "status"], timeout=5
    )
    if code == 0 and out.strip().upper() == "RUNNING":
        return "networkmanager"
    if Path("/etc/netplan").is_dir() and any(Path("/etc/netplan").glob("*.y*ml")):
        return "netplan"
    if Path("/etc/dhcpcd.conf").exists():
        return "dhcpcd"
    return "unknown"


def _is_wifi_iface(iface):
    code, out, _ = run(["nmcli", "-t", "-f", "DEVICE,TYPE", "device"])
    if code != 0:
        return False
    for line in out.splitlines():
        parts = line.split(":")
        if len(parts) == 2 and parts[0] == iface:
            return parts[1] == "wifi"
    return False


@app.get("/api/network")
def network_get():
    """Devuelve la configuración de red actual."""
    backend = _detect_backend()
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
    if backend == "netplan" and Path(NETPLAN_FILE).exists():
        current = Path(NETPLAN_FILE).read_text()
    return jsonify({
        "backend": backend,
        "interface": iface,
        "current_ip": ip,
        "gateway": gw,
        "is_wifi": backend == "networkmanager" and _is_wifi_iface(iface),
        "managed_config": current,
    })


@app.post("/api/network")
def network_set():
    """Configura IP fija según el backend detectado (y une a WiFi si se pide)."""
    data = request.get_json(force=True)

    # Si no viene la máscara (ej. "192.168.1.10" en vez de ".../24"), nmcli
    # y netplan la interpretan como /32 (un solo host, sin ruta a la red) y
    # queda una red rota sin avisar. Mejor asumir /24 (lo normal en una LAN
    # de casa) y decirlo explícitamente, que fallar en silencio.
    warning = None
    ip_cidr = data.get("ip_cidr", "")
    if ip_cidr and "/" not in ip_cidr:
        data["ip_cidr"] = f"{ip_cidr}/24"
        warning = (f"No especificaste la máscara de red, así que se asumió "
                   f"/24 ({data['ip_cidr']}). Si tu red usa otra, escribila "
                   f"a mano (ej. 192.168.1.10/24).")

    backend = _detect_backend()
    if backend == "networkmanager":
        result = _network_set_networkmanager(data)
    elif backend == "netplan":
        result = _network_set_netplan(data)
    else:
        result = {"ok": False, "backend": backend,
                   "output": f"Backend de red no soportado: {backend}"}

    if result.get("ok"):
        # El dominio local (nopasaran.lan) apunta a una IP fija guardada en
        # Pi-hole: si la IP del equipo cambió acá y no se actualiza también
        # ahí, el dominio sigue resolviendo a la dirección vieja.
        try:
            pihole.set_local_a(LOCAL_DOMAIN, data["ip_cidr"].split("/")[0])
        except Exception as exc:  # noqa: BLE001
            result["output"] = (result.get("output") or "") + (
                f"\n\n(No se pudo actualizar el dominio local "
                f"{LOCAL_DOMAIN}, puede seguir apuntando a la IP vieja: "
                f"{exc})"
            )

    if warning:
        result["output"] = warning + "\n\n" + (result.get("output") or "")
    return jsonify(result)


def _network_set_netplan(data):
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
    return {
        "ok": code == 0,
        "backend": "netplan",
        "written": NETPLAN_FILE,
        "config": yaml_text,
        "output": out or err,
    }


def _network_set_networkmanager(data):
    """IP fija (y join a WiFi opcional) vía nmcli, para hosts NetworkManager.

    Cuerpo esperado: interface, ip_cidr, gateway, dns[], y opcionalmente
    ssid/psk para unirse primero a una red WiFi (targets solo-WiFi como el
    Raspberry Pi Zero 2 W).
    """
    iface = data["interface"]
    ip_cidr = data["ip_cidr"]
    gateway = data["gateway"]
    dns = " ".join(data.get("dns", ["127.0.0.1"]))
    ssid = data.get("ssid")
    psk = data.get("psk", "")
    logs = []

    if ssid:
        code, out, err = run(
            ["nmcli", "device", "wifi", "connect", ssid, "password", psk],
            timeout=30,
        )
        logs.append(out or err)
        if code != 0:
            return {"ok": False, "backend": "networkmanager",
                    "output": "\n".join(logs)}

    _, con_name, _ = run([
        "sh", "-c",
        f"nmcli -t -f NAME,DEVICE con show --active | "
        f"awk -F: '$2==\"{iface}\" {{print $1; exit}}'",
    ])
    if not con_name:
        logs.append(f"No hay conexión activa en la interfaz {iface}")
        return {"ok": False, "backend": "networkmanager",
                "output": "\n".join(logs)}

    code, out, err = run([
        "nmcli", "con", "mod", con_name,
        "ipv4.addresses", ip_cidr,
        "ipv4.gateway", gateway,
        "ipv4.dns", dns,
        "ipv4.method", "manual",
    ])
    logs.append(out or err)
    if code != 0:
        return {"ok": False, "backend": "networkmanager",
                "output": "\n".join(logs)}

    code, out, err = run(["nmcli", "con", "up", con_name], timeout=30)
    logs.append(out or err)
    return {"ok": code == 0, "backend": "networkmanager",
            "output": "\n".join(logs)}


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


def _resume_client(ip):
    # Grupo 0 = Default (con todas las listas). Reactiva el bloqueo.
    pihole.set_client_group(ip, [0], comment=f"activo NoPasaran {ip}")


def _do_pause(ip, minutes):
    """Pausa un dispositivo (por IP) y persiste el vencimiento si tiene uno."""
    if minutes:
        expires = time.time() + int(minutes) * 60
        _pause_client(ip, f"pausa {minutes}min NoPasaran {ip}")
        with _pauses_lock:
            pauses = _load_pauses()
            pauses[ip] = expires
            _save_pauses(pauses)
        return {"ok": True, "ip": ip, "paused": True,
                "expires_at": expires, "remaining_seconds": int(minutes) * 60}
    # Pausa indefinida: sin vencimiento.
    _pause_client(ip, f"pausa NoPasaran {ip}")
    with _pauses_lock:
        pauses = _load_pauses()
        pauses.pop(ip, None)
        _save_pauses(pauses)
    return {"ok": True, "ip": ip, "paused": True,
            "expires_at": None, "remaining_seconds": None}


def _do_resume(ip):
    """Reactiva el filtro para un dispositivo (por IP)."""
    _resume_client(ip)
    with _pauses_lock:
        pauses = _load_pauses()
        pauses.pop(ip, None)
        _save_pauses(pauses)
    return {"ok": True, "ip": ip, "paused": False}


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
    try:
        return jsonify(_do_pause(ip, data.get("minutes")))
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "ip": ip, "error": str(exc)})


@app.post("/api/device/resume")
def device_resume():
    """Reactiva el filtro para este dispositivo (vuelve al grupo Default)."""
    ip = _client_ip()
    try:
        return jsonify(_do_resume(ip))
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "ip": ip, "error": str(exc)})


# ------------------------------------------------- dispositivos de la red

def _valid_ip(value):
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


@app.get("/api/devices")
def devices_list():
    """Todos los dispositivos vistos en la red, con su estado de filtro."""
    try:
        pihole.auth()
        net = pihole._req("GET", "/network/devices").get("devices", [])
        managed = pihole._req("GET", "/clients").get("clients", [])
        managed_groups = {c["client"]: c.get("groups", []) for c in managed}
        unfiltered = pihole.group_id(UNFILTERED_GROUP)
        with _pauses_lock:
            pauses = _load_pauses()

        by_ip = {}
        for dev in net:
            for entry in dev.get("ips", []):
                ip = entry.get("ip")
                if not ip or not _valid_ip(ip):
                    continue
                groups = managed_groups.get(ip, [0])
                paused = unfiltered is not None and groups == [unfiltered]
                expires = pauses.get(ip)
                remaining = (max(0, int(expires - time.time()))
                             if paused and expires else None)
                by_ip[ip] = {
                    "ip": ip,
                    "hostname": entry.get("name") or None,
                    "last_seen": entry.get("lastSeen"),
                    "paused": paused,
                    "expires_at": expires,
                    "remaining_seconds": remaining,
                }

        result = sorted(by_ip.values(),
                         key=lambda d: d["last_seen"] or 0, reverse=True)
        return jsonify({"ok": True, "devices": result})
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "devices": [], "error": str(exc)})


@app.post("/api/devices/<ip>/pause")
def devices_pause(ip):
    """Pausa el filtro para cualquier dispositivo de la red, por IP."""
    if not _valid_ip(ip):
        return jsonify({"ok": False, "ip": ip, "error": "IP inválida"}), 400
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(_do_pause(ip, data.get("minutes")))
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "ip": ip, "error": str(exc)})


@app.post("/api/devices/<ip>/resume")
def devices_resume(ip):
    """Reactiva el filtro para cualquier dispositivo de la red, por IP."""
    if not _valid_ip(ip):
        return jsonify({"ok": False, "ip": ip, "error": "IP inválida"}), 400
    try:
        return jsonify(_do_resume(ip))
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "ip": ip, "error": str(exc)})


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


# Directiva de dnsmasq que limita cuánto puede durar una respuesta en caché.
# Sin esto, un dominio resuelto mientras un dispositivo estaba en pausa
# queda cacheado con el TTL real que le puso el servidor de destino (pueden
# ser varios minutos), así que reactivar el bloqueo tarda en notarse en el
# celular. Con un tope bajo, tanto pausar como reactivar se notan rápido y
# de forma pareja, en vez de depender del TTL de cada dominio.
_SHORT_TTL_DIRECTIVE = "max-ttl=30"


def _ensure_short_ttl():
    """Al arrancar, se fija (una vez) de que el TTL máximo esté acotado.

    Reintenta hasta que Pi-hole esté arriba; no hace falta que corra de
    nuevo salvo que se reinicie el volumen de datos de Pi-hole desde cero.
    """
    for _ in range(30):
        try:
            pihole.auth()
            lines = pihole._req("GET", "/config/misc/dnsmasq_lines") \
                .get("config", {}).get("misc", {}).get("dnsmasq_lines", [])
            if _SHORT_TTL_DIRECTIVE not in lines:
                pihole._req(
                    "PUT",
                    f"/config/misc/dnsmasq_lines/"
                    f"{urllib.parse.quote(_SHORT_TTL_DIRECTIVE)}",
                )
            return
        except Exception:  # noqa: BLE001
            time.sleep(5)


threading.Thread(target=_ensure_short_ttl, daemon=True).start()


# Lista extra de rastreo/publicidad genérica (no de una app en particular).
# Deliberadamente NO se agregan listas que bloquean dominios compartidos con
# contenido real (ej. "todo facebook.com" o el CDN de video de YouTube):
# rompen la app en vez de sacar el anuncio. Los anuncios DENTRO de apps como
# Instagram o YouTube no se pueden bloquear por DNS sin romper la app — ver
# README.md para la alternativa real (navegador + bloqueador tipo uBlock).
_EXTRA_BLOCKLIST_URL = (
    "https://raw.githubusercontent.com/anudeepND/blacklist/master/adservers.txt"
)


def _ensure_extra_blocklist():
    """Al arrancar, agrega (una sola vez) la lista de rastreo extra."""
    for _ in range(30):
        try:
            pihole.auth()
            lists = pihole._req("GET", "/lists").get("lists", [])
            if any(item.get("address") == _EXTRA_BLOCKLIST_URL for item in lists):
                return
            pihole._req("POST", "/lists?type=block", {
                "address": _EXTRA_BLOCKLIST_URL,
                "comment": "NoPasaran: rastreo/publicidad generica (anudeepND)",
                "groups": [0],
                "enabled": True,
            })
            pihole._req("POST", "/action/gravity")
            return
        except Exception:  # noqa: BLE001
            time.sleep(5)


threading.Thread(target=_ensure_extra_blocklist, daemon=True).start()


# --------------------------------------------------------------- config

_config_file = Path(os.environ.get("REPO_DIR", "/repo")) / "data" / "config.json"
_config_lock = threading.Lock()
_DEFAULT_CONFIG = {"auto_update": True}
AUTO_UPDATE_INTERVAL = int(os.environ.get("AUTO_UPDATE_INTERVAL_MIN", "60")) * 60


def _load_config():
    try:
        return {**_DEFAULT_CONFIG, **json.loads(_config_file.read_text())}
    except Exception:  # noqa: BLE001
        return dict(_DEFAULT_CONFIG)


def _save_config(cfg):
    try:
        _config_file.parent.mkdir(parents=True, exist_ok=True)
        _config_file.write_text(json.dumps(cfg))
    except Exception:  # noqa: BLE001
        pass


@app.get("/api/config")
def config_get():
    with _config_lock:
        cfg = _load_config()
    return jsonify({
        "ok": True,
        "auto_update": cfg.get("auto_update", True),
        "tz": os.environ.get("TZ", ""),
        "local_domain": LOCAL_DOMAIN,
    })


@app.post("/api/config")
def config_set():
    data = request.get_json(silent=True) or {}
    with _config_lock:
        cfg = _load_config()
        if "auto_update" in data:
            cfg["auto_update"] = bool(data["auto_update"])
        _save_config(cfg)
    return jsonify({"ok": True, "auto_update": cfg.get("auto_update", True)})


def _auto_update_watcher():
    """Hilo de fondo: revisa cada tanto si hay una versión nueva.

    Si la auto-actualización está activa, se aplica sola (git pull +
    docker compose up). Si está desactivada, no toca nada: el panel igual
    va a mostrar el aviso de "versión nueva" para que el usuario decida.
    """
    while True:
        time.sleep(AUTO_UPDATE_INTERVAL)
        with _config_lock:
            enabled = _load_config().get("auto_update", True)
        if not enabled:
            continue
        run(["git", "fetch", "--quiet"], cwd=REPO_DIR)
        _, local, _ = run(["git", "rev-parse", "HEAD"], cwd=REPO_DIR)
        _, remote, _ = run(["git", "rev-parse", "@{u}"], cwd=REPO_DIR)
        if local and remote and local != remote:
            code, _, _ = run(["git", "pull", "--ff-only"], cwd=REPO_DIR)
            if code == 0:
                run(["docker", "compose", "up", "-d", "--build"],
                    cwd=REPO_DIR, timeout=600)


threading.Thread(target=_auto_update_watcher, daemon=True).start()


# ------------------------------------------------------------------- estático

@app.get("/")
def index():
    return send_from_directory("static", "index.html")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PANEL_PORT)
