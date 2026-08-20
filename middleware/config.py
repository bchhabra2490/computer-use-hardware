"""Broker settings for the hardware MCP server.

MQTT_HOST should be the Raspberry Pi LAN IP (see pi/).
Default 127.0.0.1 is only for local unit tests.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent


@dataclass(frozen=True)
class BrokerConfig:
    host: str
    port: int
    username: str
    password: str
    client_id: str
    ack_timeout: float
    done_timeout: float
    stale_after: float
    log_path: str


def load_broker() -> BrokerConfig:
    log_path = os.environ.get("MQTT_LOG_FILE", str(ROOT / "mqtt.log")).strip()
    return BrokerConfig(
        host=os.environ.get("MQTT_HOST", "127.0.0.1").strip() or "127.0.0.1",
        port=int(os.environ.get("MQTT_PORT", "1883")),
        username=os.environ.get("MQTT_USERNAME", "").strip(),
        password=os.environ.get("MQTT_PASSWORD", "").strip(),
        client_id=os.environ.get("MQTT_CLIENT_ID", "hardware-mcp").strip() or "hardware-mcp",
        ack_timeout=float(os.environ.get("MQTT_ACK_TIMEOUT", "2")),
        done_timeout=float(os.environ.get("MQTT_DONE_TIMEOUT", "10")),
        stale_after=float(os.environ.get("MQTT_STALE_AFTER", "5")),
        log_path=log_path or str(ROOT / "mqtt.log"),
    )
