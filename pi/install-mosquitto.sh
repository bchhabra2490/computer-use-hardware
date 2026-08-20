#!/usr/bin/env bash
# Run on the Raspberry Pi (or via: ssh pi@HOST 'bash -s' < pi/install-mosquitto.sh)
set -euo pipefail

export DEBIAN_FRONTEND=noninteractive
sudo apt-get update
sudo apt-get install -y mosquitto mosquitto-clients

sudo tee /etc/mosquitto/conf.d/hardware.conf >/dev/null <<'CONF'
listener 1883 0.0.0.0
protocol mqtt
allow_anonymous true
connection_messages true
CONF

sudo systemctl enable mosquitto
sudo systemctl restart mosquitto
sudo systemctl --no-pager --full status mosquitto || true

echo
echo "Listening:"
ss -lnt 2>/dev/null | grep 1883 || netstat -lnt 2>/dev/null | grep 1883 || true
echo
echo "LAN IPs (use one as MQTT_BROKER / MQTT_HOST):"
hostname -I
echo
echo "Local smoke test:"
timeout 3 mosquitto_sub -h 127.0.0.1 -t '$SYS/broker/uptime' -C 1 || true
