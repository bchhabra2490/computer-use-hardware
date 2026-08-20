# Computer-use hardware

MQTT + MCP bridge so the computer-use agent can turn ESP32-connected devices on and off, and **know whether the action finished**.

```
Voice / agent
    → mcp_call control_hardware(node, component, action)
        → middleware waits on this same call
            → MQTT  hw/<node>/command
                → ESP32: msg_received, then do the work, then action_end
                    → middleware returns {ok, result, events}
```

Each ESP32 is a **node** with a unique name. It registers itself (`hello`) with every **component** wired to it (lamp, fan, …). The agent talks to components, not raw topics.

## 1. MQTT broker (Raspberry Pi)

The broker runs on a Pi so ESP32s stay connected if this laptop sleeps. See **[pi/README.md](pi/README.md)**.

```bash
rsync -az --exclude node_modules pi/ pi@192.168.1.69:~/hardware-mqtt/
ssh pi 'cd ~/hardware-mqtt && chmod +x install-mosquitto.sh && ./install-mosquitto.sh'
```

Copy the Pi’s LAN IP into:

| Place | Setting |
|-------|---------|
| `hardware-code/*/secrets.h` | `MQTT_BROKER` |
| `middleware/.env` | `MQTT_HOST` |
| computer-use `mcp.json` | `MQTT_HOST` |

Then reflash each board and restart the orchestrator.

Watch incoming MQTT (hello every 2s, commands, events):

```bash
tail -f mqtt.log
```

## 2. Handshake

| Topic | Who writes | Retained | Purpose |
|-------|------------|----------|---------|
| `hw/{node}/hello` | ESP32 | yes | Heartbeat every **2s** plus registration. LWT republishes `online: false`. Middleware marks the node disconnected if the last ping is older than **5s**. |
| `hw/{node}/command` | middleware | no | `{v, request_id, component, action}` |
| `hw/{node}/events` | ESP32 | no | `msg_received` then `action_end` |

Command:

```json
{"v":1,"request_id":"6be11847","component":"lamp","action":"on"}
```

Events, same `request_id`:

```json
{"v":1,"request_id":"6be11847","node":"office","component":"lamp","event":"msg_received"}
{"v":1,"request_id":"6be11847","node":"office","component":"lamp","event":"action_end","result":"action_success","state":"on"}
```

`result` is `action_success` or `action_failed`. Middleware waits for `action_end` before the MCP tool returns.

Timeouts (env): **2s** with no `msg_received` → board never saw the command. **10s** after ACK with no `action_end` → it heard the command but never finished. If `hello` flips offline mid-wait, or last ping is older than **5s** → `node_disconnected`.

## 3. Middleware (MCP server)

```bash
cd middleware
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python cli.py list
python server.py
```

Tools:

| Tool | What it does |
|------|----------------|
| `list_hardware` | Live registry: components, `online`, `last_ping_time` |
| `get_hardware_status` | Last known online/state for a node or component |
| `control_hardware` | Send on/off and **block until `action_end`** |

CLI:

```bash
python cli.py list
python cli.py status office
python cli.py control office lamp on
```

`devices.json` is gone. Nodes exist only after they register.

## 4. Hook it up to the computer-use agent

In `computer-use-agent/mcp.json`:

```json
"hardware": {
  "command": "/Users/b-eq/Desktop/projects/computer-use-hardware/middleware/.venv/bin/python",
  "args": ["/Users/b-eq/Desktop/projects/computer-use-hardware/middleware/server.py"],
  "env": {
    "MQTT_HOST": "192.168.1.69",
    "MQTT_PORT": "1883"
  }
}
```

Restart the orchestrator. “Turn on the lamp” should `list_hardware` if needed, then `control_hardware`. The spoken reply can use `ok` / `result` / `message` from that one call.

## 5. ESP32 firmware

Arduino IDE:

1. Boards: **esp32 by Espressif** (Dev Module).
2. Library Manager: **PubSubClient** by Nick O’Leary.
3. Open `hardware-code/office/office.ino` (Office board) or `hardware-code/fan/fan.ino`.
4. Copy `secrets.example.h` → `secrets.h`. Fill in Wi-Fi and the **Raspberry Pi** LAN IP as `MQTT_BROKER` (not `127.0.0.1`).
5. Flash.

The Office board registers as node `office` (name **Office board**) with component `lamp` (the blue RGB LED). The fan sketch is node `fan` / component `fan`. One board can own several components:

```cpp
nodeAddRelay("lamp", 26, true, 2);
nodeAddRelay("fan", 27, true, -1);
```

Wiring (mains on the relay side only):

```
ESP32 5V (or 3.3V if the module is 3.3V)  →  relay VCC
ESP32 GND                                 →  relay GND
ESP32 GPIO 26                             →  relay IN
Onboard LED (GPIO 2) mirrors that relay for debugging without a load.
```

Cheap relay boards are usually **active-LOW**. If it inverts, set `RELAY_ACTIVE_LOW 0` in `secrets.h`.

**Mains:** switch the live conductor through COM/NO. Unplug before wiring.

Serial Monitor at 115200.
