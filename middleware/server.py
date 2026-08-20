#!/usr/bin/env python3
"""MCP server: computer-use agent tools → MQTT handshake with ESP32 nodes."""

from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

warnings.filterwarnings(
    "ignore",
    message="Field 'lifespan' has an incomplete definition",
    module="pydantic_settings",
)

from mcp.server.fastmcp import FastMCP

from config import load_broker
from mqtt_bus import MqttBus

BUS = MqttBus(load_broker())
mcp = FastMCP("hardware")


def _ok(data: dict | list) -> str:
    return json.dumps(data, indent=2)


def _ensure_bus() -> dict | None:
    BUS.start()
    if not BUS.wait_ready(3.0):
        broker = load_broker()
        return {
            "ok": False,
            "error": "broker_unreachable",
            "message": f"MQTT broker not reachable at {broker.host}:{broker.port}",
        }
    return None


def _list_nodes() -> str:
    error = _ensure_bus()
    if error:
        return _ok(error)
    snapshot = BUS.snapshot()
    snapshot["ok"] = True
    if not snapshot["nodes"]:
        snapshot["message"] = "No ESP32 has registered yet. Power a board and wait for its hello."
    return _ok(snapshot)


@mcp.tool()
def list_devices() -> str:
    """List ESP32 nodes, components, online/offline state, and last_ping_time.

    A node is online only if its last hello/event was received within 5 seconds.
    Call this when you are unsure which node owns a lamp, fan, or other component.
    """
    return _list_nodes()


@mcp.tool()
def list_hardware() -> str:
    """Same as list_devices. Kept so older prompts that say list_hardware still work."""
    return _list_nodes()


@mcp.tool()
def get_hardware_status(node: str, component: str = "") -> str:
    """Get the last known state of an ESP32 node, or one component on that node.

    Args:
        node: ESP32 name from list_hardware, e.g. "office" or "Office board".
        component: Optional component id, e.g. "lamp" or "fan". Empty returns the whole node.
    """
    error = _ensure_bus()
    if error:
        return _ok(error)
    info = BUS.get(node, component or None)
    if info is None:
        return _ok(
            {
                "ok": False,
                "error": "not_found",
                "message": f"Unknown node {node!r}"
                + (f" or component {component!r}" if component else "")
                + ". Call list_hardware.",
            }
        )
    info["ok"] = True
    return _ok(info)


@mcp.tool()
def control_hardware(node: str, component: str, action: str) -> str:
    """Send a command to a component on an ESP32 and wait until the board reports action_end.

    Returns ok=true only when the board sends action_end with action_success.
    Timeouts distinguish "never acknowledged" from "acknowledged but never finished".

    Args:
        node: ESP32 name, e.g. "office" or "Office board".
        component: Component on that board, e.g. "lamp" or "fan".
        action: "on" or "off".
    """
    error = _ensure_bus()
    if error:
        return _ok(error)
    return _ok(BUS.control(node, component, action))


if __name__ == "__main__":
    BUS.start()
    mcp.run()
