#!/usr/bin/env python3
"""
Homelab Dashboard Monitor
Lightweight system metrics and service health API — no pip dependencies.
"""
import json
import os
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

PORT = int(os.environ.get("PORT", 7888))
NAS_IP = os.environ.get("NAS_IP", "").strip()
NAS_COMMUNITY = os.environ.get("NAS_COMMUNITY", "public").strip()
DATA_FILE = "/data/services.json"

# Paths to host's /proc files (mounted read-only by docker-compose)
HOST_PROC = "/host_proc"
HOST_ROOT = "/host_root"

REAL_FS = {"ext2", "ext3", "ext4", "xfs", "btrfs", "zfs", "vfat", "ntfs", "f2fs", "jfs"}

# ── Shared state ──────────────────────────────────────────────────────────────

_lock = threading.Lock()
_state = {
    "cpu": 0.0,
    "mem": {"total": 0, "used": 0, "available": 0, "percent": 0},
    "load": [0.0, 0.0, 0.0],
    "uptime": 0,
    "net": {"rx_bps": 0, "tx_bps": 0},
    "disks": [],
    "services": {},
    "nas": None,
}
_services = []

# ── Persistence ───────────────────────────────────────────────────────────────

def load_services():
    global _services
    try:
        with open(DATA_FILE) as f:
            _services = json.load(f)
    except Exception:
        _services = []


def save_services():
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(DATA_FILE, "w") as f:
        json.dump(_services, f, indent=2)


# ── CPU ───────────────────────────────────────────────────────────────────────

_prev_cpu = None


def read_cpu():
    global _prev_cpu
    try:
        with open(f"{HOST_PROC}/stat") as f:
            line = f.readline()
        vals = list(map(int, line.split()[1:]))
        # user, nice, system, idle, iowait, irq, softirq, steal
        idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
        total = sum(vals[:8]) if len(vals) >= 8 else sum(vals)
        if _prev_cpu:
            prev_total, prev_idle = _prev_cpu
            d_total = total - prev_total
            d_idle = idle - prev_idle
            pct = round(100.0 * (d_total - d_idle) / d_total, 1) if d_total else 0.0
        else:
            pct = 0.0
        _prev_cpu = (total, idle)
        return pct
    except Exception:
        return 0.0


# ── Memory ────────────────────────────────────────────────────────────────────

def read_mem():
    info = {}
    try:
        with open(f"{HOST_PROC}/meminfo") as f:
            for line in f:
                parts = line.split(":")
                if len(parts) == 2:
                    info[parts[0].strip()] = int(parts[1].split()[0]) * 1024
        total = info.get("MemTotal", 0)
        avail = info.get("MemAvailable", info.get("MemFree", 0))
        used = total - avail
        pct = round(100.0 * used / total, 1) if total else 0
        return {"total": total, "used": used, "available": avail, "percent": pct}
    except Exception:
        return {"total": 0, "used": 0, "available": 0, "percent": 0}


# ── Load & Uptime ─────────────────────────────────────────────────────────────

def read_load():
    try:
        with open(f"{HOST_PROC}/loadavg") as f:
            parts = f.read().split()
        return [float(parts[0]), float(parts[1]), float(parts[2])]
    except Exception:
        return [0.0, 0.0, 0.0]


def read_uptime():
    try:
        with open(f"{HOST_PROC}/uptime") as f:
            return int(float(f.read().split()[0]))
    except Exception:
        return 0


# ── Network ───────────────────────────────────────────────────────────────────

_prev_net = None
_SKIP_IFACES = {"lo"}
_SKIP_PREFIXES = ("veth", "br-", "docker", "cni", "flannel", "weave")


def read_net():
    global _prev_net
    try:
        with open(f"{HOST_PROC}/net/dev") as f:
            lines = f.readlines()[2:]  # skip two header lines
        rx_total = tx_total = 0
        for line in lines:
            parts = line.split()
            iface = parts[0].rstrip(":")
            if iface in _SKIP_IFACES or iface.startswith(_SKIP_PREFIXES):
                continue
            rx_total += int(parts[1])
            tx_total += int(parts[9])
        now = time.monotonic()
        if _prev_net:
            prev_time, prev_rx, prev_tx = _prev_net
            dt = now - prev_time
            rx_bps = int((rx_total - prev_rx) / dt) if dt > 0 else 0
            tx_bps = int((tx_total - prev_tx) / dt) if dt > 0 else 0
        else:
            rx_bps = tx_bps = 0
        _prev_net = (now, rx_total, tx_total)
        return {"rx_bps": max(0, rx_bps), "tx_bps": max(0, tx_bps)}
    except Exception:
        return {"rx_bps": 0, "tx_bps": 0}


# ── Disk ──────────────────────────────────────────────────────────────────────

def read_disks():
    disks = []
    seen_devs = set()
    try:
        with open(f"{HOST_PROC}/mounts") as f:
            lines = f.readlines()
        for line in lines:
            parts = line.split()
            if len(parts) < 3:
                continue
            device, mount, fstype = parts[0], parts[1], parts[2]
            if fstype not in REAL_FS or device in seen_devs:
                continue
            seen_devs.add(device)
            try:
                st = os.statvfs(HOST_ROOT + mount)
                total = st.f_blocks * st.f_frsize
                free = st.f_bfree * st.f_frsize
                used = total - free
                if total > 1024 * 1024:  # skip < 1 MB
                    disks.append({
                        "mount": mount,
                        "device": device,
                        "total": total,
                        "used": used,
                        "free": free,
                        "percent": round(100.0 * used / total, 1),
                    })
            except Exception:
                pass
    except Exception:
        pass
    return disks


# ── Service health checks ─────────────────────────────────────────────────────

def check_port(port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except Exception:
        return False


def services_loop():
    while True:
        snapshot = list(_services)
        results = {}
        for svc in snapshot:
            port = svc.get("port")
            if port:
                results[svc["name"]] = check_port(int(port))
        with _lock:
            _state["services"] = results
        time.sleep(5)


# ── Synology NAS via SNMP ─────────────────────────────────────────────────────

def _snmp_get(oid: str) -> str | None:
    try:
        r = subprocess.run(
            ["snmpget", "-v", "2c", "-c", NAS_COMMUNITY, "-OvqU", NAS_IP, oid],
            capture_output=True, text=True, timeout=5,
        )
        return r.stdout.strip().strip('"') or None
    except Exception:
        return None


def _snmp_walk(oid: str) -> list[str]:
    try:
        r = subprocess.run(
            ["snmpwalk", "-v", "2c", "-c", NAS_COMMUNITY, "-OqU", NAS_IP, oid],
            capture_output=True, text=True, timeout=10,
        )
        return [l.strip().strip('"') for l in r.stdout.splitlines() if l.strip()]
    except Exception:
        return []


def nas_loop():
    while True:
        if not NAS_IP:
            time.sleep(60)
            continue
        try:
            nas: dict = {}
            model = _snmp_get(".1.3.6.1.4.1.6574.1.5.1.0")
            dsm = _snmp_get(".1.3.6.1.4.1.6574.1.5.3.0")
            if model:
                nas["model"] = model
                nas["dsm"] = dsm or ""

            vol_names = _snmp_walk(".1.3.6.1.4.1.6574.2.1.1.2")
            vol_total = _snmp_walk(".1.3.6.1.4.1.6574.2.1.1.4")
            vol_free = _snmp_walk(".1.3.6.1.4.1.6574.2.1.1.6")
            volumes = []
            for i, name in enumerate(vol_names):
                try:
                    total_mb = int(vol_total[i])
                    free_mb = int(vol_free[i])
                    total = total_mb * 1024 * 1024
                    free = free_mb * 1024 * 1024
                    used = total - free
                    volumes.append({
                        "name": name,
                        "total": total,
                        "used": used,
                        "free": free,
                        "percent": round(100.0 * used / total, 1) if total else 0,
                    })
                except Exception:
                    pass
            if volumes:
                nas["volumes"] = volumes

            disk_models = _snmp_walk(".1.3.6.1.4.1.6574.2.2.1.2")
            disk_temps = _snmp_walk(".1.3.6.1.4.1.6574.2.2.1.6")
            disks = []
            for i, dm in enumerate(disk_models):
                entry = {"model": dm}
                try:
                    entry["temp"] = int(disk_temps[i])
                except Exception:
                    pass
                disks.append(entry)
            if disks:
                nas["disks"] = disks

            with _lock:
                _state["nas"] = nas if nas else None
        except Exception:
            with _lock:
                _state["nas"] = None
        time.sleep(10)


# ── Metrics polling loop ──────────────────────────────────────────────────────

def metrics_loop():
    while True:
        cpu = read_cpu()
        mem = read_mem()
        load = read_load()
        uptime = read_uptime()
        net = read_net()
        disks = read_disks()
        with _lock:
            _state["cpu"] = cpu
            _state["mem"] = mem
            _state["load"] = load
            _state["uptime"] = uptime
            _state["net"] = net
            _state["disks"] = disks
        time.sleep(1)


# ── HTTP request handler ──────────────────────────────────────────────────────

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass  # silence access logs

    def _send_json(self, code: int, data: object):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/health":
            self._send_json(200, {"status": "ok"})
        elif path == "/stats":
            with _lock:
                data = dict(_state)
                data["services_list"] = list(_services)
            self._send_json(200, data)
        elif path == "/services":
            self._send_json(200, {"services": list(_services)})
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):
        global _services
        if self.path != "/services":
            self._send_json(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length))
        except Exception:
            self._send_json(400, {"error": "invalid json"})
            return

        action = body.get("action")
        if action == "add":
            svc = body.get("service", {})
            if not svc.get("name"):
                self._send_json(400, {"error": "name required"})
                return
            for i, s in enumerate(_services):
                if s["name"] == svc["name"]:
                    _services[i] = svc
                    break
            else:
                _services.append(svc)
            save_services()
            self._send_json(200, {"ok": True})

        elif action == "delete":
            name = body.get("name")
            _services = [s for s in _services if s["name"] != name]
            save_services()
            self._send_json(200, {"ok": True})

        elif action == "reorder":
            new_list = body.get("services", [])
            if isinstance(new_list, list):
                _services = new_list
                save_services()
            self._send_json(200, {"ok": True})

        else:
            self._send_json(400, {"error": f"unknown action: {action}"})


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    load_services()
    threading.Thread(target=metrics_loop, daemon=True).start()
    threading.Thread(target=services_loop, daemon=True).start()
    if NAS_IP:
        threading.Thread(target=nas_loop, daemon=True).start()
    print(f"Homelab monitor running on :{PORT}")
    HTTPServer(("", PORT), Handler).serve_forever()
