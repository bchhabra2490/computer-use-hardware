#!/usr/bin/env python3
"""Talk to ESP32 nodes over MQTT without going through MCP."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from config import load_broker
from mqtt_bus import MqttBus


def main() -> int:
    parser = argparse.ArgumentParser(description="MQTT handshake CLI for ESP32 nodes")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="Show registered nodes and components")
    sub.add_parser("watch", help="Stay connected; append incoming MQTT to mqtt.log")
    status = sub.add_parser("status", help="Show one node or component")
    status.add_argument("node")
    status.add_argument("component", nargs="?", default="")
    control = sub.add_parser("control", help="Send on/off and wait for action_end")
    control.add_argument("node")
    control.add_argument("component")
    control.add_argument("action", choices=["on", "off"])
    args = parser.parse_args()

    bus = MqttBus(load_broker())
    bus.start()
    if not bus.wait_ready(4.0):
        print("Could not connect to MQTT broker", file=sys.stderr)
        return 1

    try:
        if args.cmd == "watch":
            print(f"logging MQTT to {bus.broker.log_path}", flush=True)
            print("Ctrl-C to stop", flush=True)
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                print("", flush=True)
                return 0
        if args.cmd == "list":
            print(json.dumps(bus.snapshot(), indent=2))
            return 0
        if args.cmd == "status":
            info = bus.get(args.node, args.component or None)
            if info is None:
                print(f"not found: {args.node} {args.component}".strip(), file=sys.stderr)
                return 2
            print(json.dumps(info, indent=2))
            return 0
        result = bus.control(args.node, args.component, args.action)
        print(json.dumps(result, indent=2))
        return 0 if result.get("ok") else 3
    finally:
        bus.stop()


if __name__ == "__main__":
    raise SystemExit(main())
