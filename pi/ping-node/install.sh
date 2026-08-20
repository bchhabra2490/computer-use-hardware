#!/usr/bin/env bash
# Run on the Raspberry Pi from ~/hardware-mqtt:  ./ping-node/install.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
export DEBIAN_FRONTEND=noninteractive

if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  sudo apt-get update
  sudo apt-get install -y nodejs npm
fi

NODE_BIN="$(command -v node)"
NODE_MAJOR="$("$NODE_BIN" -p "process.versions.node.split('.')[0]")"
if [ "$NODE_MAJOR" -lt 16 ]; then
  echo "Node 16+ is required (mqtt v5). Found: $("$NODE_BIN" -v)" >&2
  echo "On Raspberry Pi OS Bookworm: sudo apt-get install -y nodejs npm" >&2
  exit 1
fi

cd "$ROOT"
npm install --omit=dev

UNIT_SRC="$ROOT/ping-node.service"
UNIT_DST=/etc/systemd/system/ping-node.service
# Keep the unit path and node binary aligned with this Pi.
sed \
  -e "s|/home/pi/hardware-mqtt/ping-node|$ROOT|g" \
  -e "s|/usr/bin/node|$NODE_BIN|g" \
  "$UNIT_SRC" | sudo tee "$UNIT_DST" >/dev/null

sudo systemctl daemon-reload
sudo systemctl enable --now ping-node
sudo systemctl --no-pager --full status ping-node || true

echo
echo "From this Mac:  MQTT_HOST=$(hostname -I | awk '{print $1}') npm run ping"
echo "  (run inside pi/ping-node after npm install)"
