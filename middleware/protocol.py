"""MQTT topic and payload helpers for the hardware handshake."""

from __future__ import annotations

import json
from typing import Any

PROTOCOL_VERSION = 1
TOPIC_PREFIX = "hw"

EVENT_MSG_RECEIVED = "msg_received"
EVENT_ACTION_END = "action_end"
EVENT_HELLO = "hello"

RESULT_SUCCESS = "action_success"
RESULT_FAILED = "action_failed"

ALLOWED_ACTIONS = frozenset({"on", "off"})


def hello_topic(node: str) -> str:
    return f"{TOPIC_PREFIX}/{node}/hello"


def command_topic(node: str) -> str:
    return f"{TOPIC_PREFIX}/{node}/command"


def events_topic(node: str) -> str:
    return f"{TOPIC_PREFIX}/{node}/events"


def parse_topic(topic: str) -> tuple[str, str] | None:
    parts = topic.split("/")
    if len(parts) != 3 or parts[0] != TOPIC_PREFIX:
        return None
    node, kind = parts[1], parts[2]
    if not node or kind not in {"hello", "command", "events"}:
        return None
    return node, kind


def make_command(request_id: str, component: str, action: str) -> str:
    action = action.strip().lower()
    if action not in ALLOWED_ACTIONS:
        raise ValueError(f"action must be 'on' or 'off', got {action!r}")
    return json.dumps(
        {
            "v": PROTOCOL_VERSION,
            "request_id": request_id,
            "component": component,
            "action": action,
        },
        separators=(",", ":"),
    )


def _as_dict(payload: str) -> dict[str, Any] | None:
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def parse_hello(payload: str) -> dict[str, Any] | None:
    data = _as_dict(payload)
    if data is None:
        return None
    node = str(data.get("node") or "").strip()
    if not node:
        return None
    name = str(data.get("name") or data.get("display_name") or node).strip() or node
    online = data.get("online")
    if isinstance(online, str):
        online = online.lower() in {"1", "true", "online", "yes"}
    else:
        online = bool(online)
    components: list[dict[str, Any]] = []
    for raw in data.get("components") or []:
        if not isinstance(raw, dict):
            continue
        component_id = str(raw.get("id") or "").strip()
        if not component_id:
            continue
        actions = raw.get("actions") or ["on", "off"]
        if not isinstance(actions, list):
            actions = ["on", "off"]
        components.append(
            {
                "id": component_id,
                "type": str(raw.get("type") or "relay"),
                "actions": [str(a).lower() for a in actions],
            }
        )
    return {"node": node, "name": name, "online": online, "components": components, "raw": data}


def parse_event(payload: str) -> dict[str, Any] | None:
    data = _as_dict(payload)
    if data is None:
        return None
    event = str(data.get("event") or "").strip()
    request_id = str(data.get("request_id") or "").strip()
    if event not in {EVENT_MSG_RECEIVED, EVENT_ACTION_END} or not request_id:
        return None
    result = str(data.get("result") or "").strip()
    parsed = {
        "event": event,
        "request_id": request_id,
        "node": str(data.get("node") or "").strip(),
        "component": str(data.get("component") or "").strip(),
        "result": result,
        "state": str(data.get("state") or "").strip(),
        "error": str(data.get("error") or "").strip(),
        "message": str(data.get("message") or "").strip(),
        "t": str(data.get("t") or "").strip(),
    }
    uptime = data.get("uptime_ms")
    if isinstance(uptime, bool) or uptime is None:
        pass
    elif isinstance(uptime, (int, float)):
        parsed["uptime_ms"] = int(uptime)
    elif str(uptime).strip().isdigit():
        parsed["uptime_ms"] = int(str(uptime).strip())
    return parsed
