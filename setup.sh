#!/bin/bash
set -e

echo "╔══════════════════════════════════════════╗"
echo "║     Homelab Dashboard — Setup            ║"
echo "╚══════════════════════════════════════════╝"
echo ""

# Detect server IP
DEFAULT_IP=$(hostname -I | awk '{print $1}')
read -p "Server IP [$DEFAULT_IP]: " SERVER_IP
SERVER_IP=${SERVER_IP:-$DEFAULT_IP}

# NAS config
read -p "Synology NAS IP (leave blank to skip): " NAS_IP
NAS_COMMUNITY=""
if [ -n "$NAS_IP" ]; then
    read -p "SNMP community string [public]: " NAS_COMMUNITY
    NAS_COMMUNITY=${NAS_COMMUNITY:-public}
    echo ""
    echo "⚠  Make sure SNMP is enabled on your NAS:"
    echo "   DSM → Control Panel → Terminal & SNMP → SNMP tab"
    echo "   Enable SNMPv1/SNMPv2c, set community: $NAS_COMMUNITY"
fi

# Update dashboard with server IP
sed -i "s/YOUR_SERVER_IP/$SERVER_IP/g" dashboard/index.html
echo "✓ Dashboard configured for $SERVER_IP"

# Update docker-compose with NAS settings
sed -i "s/- NAS_IP=.*/- NAS_IP=$NAS_IP/" docker-compose.yml
sed -i "s/- NAS_COMMUNITY=.*/- NAS_COMMUNITY=$NAS_COMMUNITY/" docker-compose.yml
echo "✓ Docker Compose configured"

echo ""
echo "Starting containers..."
docker compose up -d --build

echo ""
echo "╔══════════════════════════════════════════╗"
echo "║  ✓ Dashboard ready!                      ║"
echo "║                                          ║"
echo "║  Dashboard:  http://$SERVER_IP:7890       "
echo "║  Monitor API: http://$SERVER_IP:7888      "
echo "║                                          ║"
echo "╚══════════════════════════════════════════╝"
