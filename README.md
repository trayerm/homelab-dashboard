# 🏠 Homelab Dashboard

A sleek, self-hosted monitoring dashboard for your homelab. Real-time system metrics, service health checks, and optional Synology NAS monitoring — all in a single-file HTML dashboard powered by a lightweight Python monitor.

![Dashboard Preview](screenshots/dashboard.png)

## ✨ Features

- **Live System Monitoring** — CPU, memory, storage, load average, and network throughput with animated graphs
- **Service Health Checks** — Automatic online/offline detection for all your containers (checks every 5 seconds)
- **Synology NAS Integration** — Storage volumes, disk info, and network stats via SNMP (no login spam in DSM logs)
- **Add / Edit / Delete Services** — Manage services directly from the dashboard UI
- **Drag & Drop Reordering** — Rearrange service cards and move them between categories
- **Custom Categories** — Create, rename, and delete categories to organize your services
- **Persistent Configuration** — Service list saved to a JSON file, survives container rebuilds
- **Dark Theme** — Polished dark UI with animated SVG graphs and smooth transitions
- **Zero Dependencies Dashboard** — Single HTML file, no build step, no frameworks
- **Lightweight Monitor** — Pure Python with no pip dependencies, ~300 lines

## 📋 Requirements

- Docker & Docker Compose
- Linux host (reads `/proc` filesystem for metrics)
- Synology NAS with SNMP enabled *(optional)*

## 🚀 Quick Start

```bash
git clone https://github.com/YOUR_USERNAME/homelab-dashboard.git
cd homelab-dashboard
./setup.sh
```

The setup script will:
1. Ask for your server's LAN IP
2. Optionally configure Synology NAS monitoring
3. Build and start the containers

**Dashboard:** `http://YOUR_IP:7890`
**Monitor API:** `http://YOUR_IP:7888`

## 📦 Manual Setup

If you prefer to configure manually:

**1. Set your server IP in the dashboard:**

```bash
sed -i 's/YOUR_SERVER_IP/192.168.1.100/g' dashboard/index.html
```

**2. Configure docker-compose.yml:**

```yaml
environment:
  - PORT=7888
  - NAS_IP=192.168.1.200    # Your NAS IP, or leave blank
  - NAS_COMMUNITY=homelab    # Your SNMP community string
```

**3. Start:**

```bash
docker compose up -d --build
```

## 🗄️ Synology NAS Setup (Optional)

The monitor uses SNMP to pull NAS stats — **no DSM API login**, so your NAS log won't be flooded with sign-in entries.

1. Open DSM → **Control Panel → Terminal & SNMP → SNMP tab**
2. Enable **SNMPv1/SNMPv2c service**
3. Set a community string (e.g. `homelab`)
4. Click **Apply**
5. Set `NAS_IP` and `NAS_COMMUNITY` in `docker-compose.yml`

**Metrics collected via SNMP:**
- Storage volumes (total/used/free per volume)
- Disk info (model, temperature)
- Network throughput (rx/tx bytes/sec)
- System info (model, DSM version, uptime)

## 🛠️ Managing Services

### From the Dashboard UI

- Click **＋** to add a new service
- Click **✏️ Edit** to enter edit mode:
  - **Drag & drop** cards to reorder or move between categories
  - **✏️** on a card to edit its details
  - **🗑** on a card to delete it
  - **📁** to add a new category
  - **Rename / Delete** buttons appear on category headers
- Click **✓ Done** to exit edit mode

### Service Configuration

| Field | Description | Example |
|-------|-------------|---------|
| Name | Service display name | `Jellyfin` |
| Port | Container's exposed port | `8096` |
| URL Path | Optional path suffix | `/web` |
| Description | Short description | `Media Server` |
| Icon URL | Direct link to icon PNG | See below |
| Color | Card accent color | `cyan`, `green`, `amber`, etc. |
| Category | Grouping category | `media`, `downloads`, `infra` |

**Icons:** Browse [dashboard-icons](https://github.com/walkxcode/dashboard-icons/tree/main/png) and use:
```
https://cdn.jsdelivr.net/gh/walkxcode/dashboard-icons/png/SERVICE_NAME.png
```

## 📡 Monitor API

The monitor exposes a simple JSON API on port `7888`:

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/stats` | GET | All system metrics, NAS data, and service health |
| `/services` | GET | List all configured services |
| `/services` | POST | Add, delete, or reorder services |
| `/health` | GET | Simple health check (returns `ok`) |

### POST /services Actions

**Add/update a service:**
```json
{
  "action": "add",
  "service": {
    "name": "Jellyfin",
    "port": 8096,
    "desc": "Media Server",
    "icon": "https://cdn.jsdelivr.net/gh/walkxcode/dashboard-icons/png/jellyfin.png",
    "color": "cyan",
    "category": "media"
  }
}
```

**Delete a service:**
```json
{ "action": "delete", "name": "Jellyfin" }
```

**Reorder all services:**
```json
{ "action": "reorder", "services": [ ... ] }
```

## 📂 Project Structure

```
homelab-dashboard/
├── dashboard/
│   └── index.html          # Single-file dashboard (HTML/CSS/JS)
├── monitor/
│   ├── monitor.py          # Python monitoring server
│   └── Dockerfile          # Alpine + net-snmp-tools
├── docker-compose.yml      # Both containers
├── setup.sh                # Interactive setup script
├── .env.example            # Environment template
└── README.md
```

## 🎨 Customization

### Colors

Available accent colors for service cards: `cyan`, `green`, `amber`, `rose`, `violet`, `blue`, `orange`

To add new colors, add CSS variables in `index.html`:
```css
:root {
  --accent-NEWCOLOR: #hexcode;
  --accent-NEWCOLOR-dim: rgba(r, g, b, 0.15);
}
```

### Refresh Rates

| Metric | Interval | Location |
|--------|----------|----------|
| Dashboard polling | 1 second | `index.html` (bottom) |
| Service health checks | 5 seconds | `monitor.py` (`services_background_loop`) |
| NAS SNMP polling | 10 seconds | `monitor.py` (`nas_background_loop`) |

### Adding to CasaOS

If you use CasaOS, the dashboard container works as a standard Docker app. Point a custom app to port `7890`.

## 🔧 Troubleshooting

**Dashboard shows "Monitor offline"**
- Verify the monitor is running: `curl http://YOUR_IP:7888/health`
- Check the IP in `dashboard/index.html` matches your server

**NAS section doesn't appear**
- Verify SNMP is enabled on your NAS
- Test from the server: `snmpwalk -v 2c -c YOUR_COMMUNITY YOUR_NAS_IP .1.3.6.1.4.1.6574.1.5.1.0`
- Check `NAS_IP` and `NAS_COMMUNITY` in `docker-compose.yml`

**Services show "Checking..." forever**
- The monitor checks ports on `127.0.0.1` — services must be on the same host
- Verify `network_mode: "host"` is set in `docker-compose.yml`

**Network stats show 0 B/s**
- The monitor needs `network_mode: "host"` to see real interfaces
- First reading is always 0 (needs two samples to calculate rate)

## 📄 License

MIT — do whatever you want with it.
