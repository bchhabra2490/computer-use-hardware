# MQTT ping / pong

Tiny Node service that proves Mosquitto is up and reachable from the LAN.

- Service on the Pi: subscribe `debug/ping`, publish `debug/pong`
- Client on the Mac: `npm run ping`

## Install on the Pi

From `~/hardware-mqtt` (this folder copied without `node_modules`):

```bash
chmod +x ping-node/install.sh
./ping-node/install.sh
```

That installs Node/npm if missing, then enables `ping-node.service` against `127.0.0.1:1883`.

## Probe from the Mac

```bash
cd pi/ping-node
npm install
MQTT_HOST=192.168.1.69 npm run ping
```

Success:

```
ping 192.168.1.69:1883 id=a1b2c3d4
pong from raspberrypi via 127.0.0.1:1883  18ms
```

Timeout means Mosquitto is down, port 1883 is blocked, or the systemd unit is not running.

## Topics

| Topic         | Direction        | Payload                          |
|---------------|------------------|----------------------------------|
| `debug/ping`  | Mac → Pi         | `{ "event": "ping", "id": "…" }` |
| `debug/pong`  | Pi → Mac         | `{ "ok": true, "event": "pong", "id": "…", "host": "…", "broker": "…", "t": "…" }` |
