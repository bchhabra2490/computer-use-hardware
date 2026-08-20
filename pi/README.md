# MQTT broker on a Raspberry Pi

Always-on Mosquitto for ESP32 boards and the laptop MCP server.

```
ESP32  --Wi-Fi-->  Pi :1883  <--LAN--  Mac middleware (MCP)
```

Do **not** use `127.0.0.1` on the ESP32. Use this Pi’s LAN IPv4 (currently `192.168.1.69`).

Give the Pi a DHCP reservation on the router so that IP stays put.

## 1. Copy this folder to the Pi

From the Mac:

```bash
rsync -az --exclude node_modules --exclude .git pi/ pi@192.168.1.69:~/hardware-mqtt/
ssh pi
cd ~/hardware-mqtt
chmod +x install-mosquitto.sh
./install-mosquitto.sh
```

That installs native Mosquitto (apt), listens on `0.0.0.0:1883`, and allows anonymous clients.

Watch traffic on the Pi:

```bash
mosquitto_sub -h 127.0.0.1 -t 'hw/#' -v
```

## 2. Point the rest of the stack at the Pi

1. `middleware/.env` (copy from `middleware/env.example`):

   ```
   MQTT_HOST=192.168.1.69
   MQTT_PORT=1883
   ```

2. Computer-use agent `mcp.json` env: `"MQTT_HOST": "192.168.1.69"`

3. Each board `secrets.h`:

   ```
   #define MQTT_BROKER "192.168.1.69"
   ```

   Then reflash.

Restart the computer-use orchestrator after changing `mcp.json`.

## 3. Broker ping (Node)

A tiny MQTT service on the Pi replies to `debug/ping` with `debug/pong`.

On the Pi (from `~/code` or `~/hardware-mqtt`):

```bash
chmod +x ping-node/install.sh
./ping-node/install.sh
```

From this Mac:

```bash
cd pi/ping-node
npm install
MQTT_HOST=192.168.1.69 npm run ping
```

Success looks like `pong from raspberrypi ... 20ms`. Timeout means Mosquitto is down, port 1883 is blocked, or `ping-node` is not running.
