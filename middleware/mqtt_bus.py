"""MQTT bus: live node registry + command handshake wait."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt

from config import BrokerConfig
from protocol import (
    ALLOWED_ACTIONS,
    EVENT_ACTION_END,
    EVENT_MSG_RECEIVED,
    RESULT_FAILED,
    RESULT_SUCCESS,
    command_topic,
    make_command,
    parse_event,
    parse_hello,
    parse_topic,
)


def _iso(ts: float) -> str:
    return (
        datetime.fromtimestamp(ts, tz=timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


@dataclass
class ComponentState:
    id: str
    type: str
    actions: list[str]
    state: str = "unknown"


@dataclass
class NodeState:
    node: str
    name: str = ""
    online: bool = False
    components: dict[str, ComponentState] = field(default_factory=dict)
    last_ping_at: float = 0.0


@dataclass
class PendingCommand:
    request_id: str
    node: str
    component: str
    action: str
    started: float
    events: list[dict] = field(default_factory=list)
    ack: threading.Event = field(default_factory=threading.Event)
    done: threading.Event = field(default_factory=threading.Event)
    disconnected: bool = False
    end_event: dict | None = None


class MqttBus:
    def __init__(self, broker: BrokerConfig) -> None:
        self.broker = broker
        self.nodes: dict[str, NodeState] = {}
        self._lock = threading.Lock()
        self._pending: dict[str, PendingCommand] = {}
        self._connected = threading.Event()
        self._log_lock = threading.Lock()
        self._log_path = Path(broker.log_path).expanduser()
        self._stop_sweeper = threading.Event()
        self._sweeper: threading.Thread | None = None
        self._client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=broker.client_id,
            protocol=mqtt.MQTTv311,
        )
        if broker.username:
            self._client.username_pw_set(broker.username, broker.password or None)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message
        self._started = False

    def start(self) -> None:
        if self._started:
            return
        self._client.connect_async(self.broker.host, self.broker.port, keepalive=30)
        self._client.loop_start()
        self._stop_sweeper.clear()
        self._sweeper = threading.Thread(target=self._sweep_loop, name="mqtt-stale", daemon=True)
        self._sweeper.start()
        self._started = True

    def stop(self) -> None:
        if not self._started:
            return
        self._stop_sweeper.set()
        self._client.loop_stop()
        self._client.disconnect()
        self._started = False
        self._connected.clear()

    def wait_connected(self, timeout: float = 3.0) -> bool:
        return self._connected.wait(timeout)

    def wait_ready(self, timeout: float = 3.0) -> bool:
        if not self.wait_connected(timeout):
            return False
        time.sleep(0.25)
        return True

    def snapshot(self) -> dict:
        with self._lock:
            nodes = [self._node_dict(node) for node in self.nodes.values()]
        nodes.sort(key=lambda row: row["node"])
        return {"nodes": nodes}

    def get(self, node_id: str, component_id: str | None = None) -> dict | None:
        node = self._find_node(node_id)
        if node is None:
            return None
        with self._lock:
            data = self._node_dict(node)
        if not component_id:
            return data
        wanted = component_id.strip().lower()
        for component in data["components"]:
            if component["id"].lower() == wanted:
                return {
                    "node": data["node"],
                    "name": data.get("name") or data["node"],
                    "online": data["online"],
                    "last_ping_time": data["last_ping_time"],
                    "component": component,
                }
        return None

    def control(self, node_id: str, component_id: str, action: str) -> dict:
        action = action.strip().lower()
        if action not in ALLOWED_ACTIONS:
            return {
                "ok": False,
                "result": RESULT_FAILED,
                "error": "invalid_action",
                "message": "action must be 'on' or 'off'",
            }
        if not self.wait_connected(self.broker.ack_timeout):
            return {
                "ok": False,
                "result": RESULT_FAILED,
                "error": "broker_unreachable",
                "message": f"MQTT broker not reachable at {self.broker.host}:{self.broker.port}",
            }

        node = self._find_node(node_id)
        if node is None:
            return {
                "ok": False,
                "result": RESULT_FAILED,
                "error": "unknown_node",
                "message": f"No ESP32 has registered as {node_id!r}. Call list_hardware.",
            }
        with self._lock:
            fresh = self._is_fresh(node)
            age = time.time() - node.last_ping_at if node.last_ping_at else None
        if not fresh:
            return {
                "ok": False,
                "result": RESULT_FAILED,
                "error": "node_disconnected",
                "node": node.node,
                "last_ping_time": _iso(node.last_ping_at) if node.last_ping_at else None,
                "message": (
                    f"Node {node.node!r} last ping was "
                    + ("never" if age is None else f"{age:.1f}s ago")
                    + f" (limit {self.broker.stale_after:.0f}s)."
                ),
            }

        component = self._find_component(node, component_id)
        if component is None:
            known = ", ".join(node.components) or "(none)"
            return {
                "ok": False,
                "result": RESULT_FAILED,
                "error": "unknown_component",
                "node": node.node,
                "message": f"Node {node.node!r} has no component {component_id!r}. Known: {known}",
            }
        if component.actions and action not in component.actions:
            return {
                "ok": False,
                "result": RESULT_FAILED,
                "error": "invalid_action",
                "node": node.node,
                "component": component.id,
                "message": f"{component.id} does not support {action!r}",
            }

        request_id = uuid.uuid4().hex[:8]
        pending = PendingCommand(
            request_id=request_id,
            node=node.node,
            component=component.id,
            action=action,
            started=time.monotonic(),
        )
        with self._lock:
            self._pending[request_id] = pending

        payload = make_command(request_id, component.id, action)
        self._log("out", command_topic(node.node), payload)
        info = self._client.publish(command_topic(node.node), payload, qos=1)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            with self._lock:
                self._pending.pop(request_id, None)
            return {
                "ok": False,
                "result": RESULT_FAILED,
                "error": "publish_failed",
                "message": f"MQTT publish failed (rc={info.rc})",
            }

        try:
            return self._wait_handshake(pending)
        finally:
            with self._lock:
                self._pending.pop(request_id, None)

    def _wait_handshake(self, pending: PendingCommand) -> dict:
        if not self._wait_ack_or_done(pending, self.broker.ack_timeout):
            return self._timeout_result(pending, "waiting_for_ack")
        if pending.disconnected and pending.end_event is None:
            return self._disconnect_result(pending)
        if pending.end_event is not None:
            return self._end_result(pending)
        if not pending.done.wait(self.broker.done_timeout):
            if pending.disconnected:
                return self._disconnect_result(pending)
            return self._timeout_result(pending, "waiting_for_action_end")
        if pending.disconnected and pending.end_event is None:
            return self._disconnect_result(pending)
        return self._end_result(pending)

    def _wait_ack_or_done(self, pending: PendingCommand, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if pending.ack.is_set() or pending.done.is_set() or pending.disconnected:
                return True
            pending.done.wait(min(0.05, deadline - time.monotonic()))
        return pending.ack.is_set() or pending.done.is_set() or pending.disconnected

    def _event_timeline(self, pending: PendingCommand) -> list[dict]:
        rows = []
        for event in pending.events:
            row = {"event": event["event"], "t_ms": event["t_ms"]}
            if event.get("t"):
                row["t"] = event["t"]
            if "uptime_ms" in event:
                row["uptime_ms"] = event["uptime_ms"]
            if event.get("result"):
                row["result"] = event["result"]
            if event.get("error"):
                row["error"] = event["error"]
            rows.append(row)
        return rows

    def _base_result(self, pending: PendingCommand) -> dict:
        return {
            "node": pending.node,
            "component": pending.component,
            "action": pending.action,
            "request_id": pending.request_id,
            "duration_ms": int((time.monotonic() - pending.started) * 1000),
            "events": self._event_timeline(pending),
        }

    def _end_result(self, pending: PendingCommand) -> dict:
        end = pending.end_event or {}
        result = end.get("result") or RESULT_FAILED
        out = self._base_result(pending)
        out.update(
            {
                "ok": result == RESULT_SUCCESS,
                "result": result,
                "state": end.get("state") or "",
            }
        )
        if end.get("error"):
            out["error"] = end["error"]
        if end.get("message"):
            out["message"] = end["message"]
        return out

    def _timeout_result(self, pending: PendingCommand, phase: str) -> dict:
        out = self._base_result(pending)
        out.update(
            {
                "ok": False,
                "result": "timeout",
                "phase": phase,
                "error": "timeout",
            }
        )
        if phase == "waiting_for_ack":
            out["message"] = (
                f"Node {pending.node!r} did not acknowledge the command. "
                "Is it powered and on Wi-Fi?"
            )
        else:
            out["message"] = (
                f"Node {pending.node!r} acknowledged the command but never sent action_end."
            )
        return out

    def _disconnect_result(self, pending: PendingCommand) -> dict:
        out = self._base_result(pending)
        out.update(
            {
                "ok": False,
                "result": RESULT_FAILED,
                "error": "node_disconnected",
                "message": f"Node {pending.node!r} went offline while the command was in flight.",
            }
        )
        return out

    def _find_node(self, node_id: str) -> NodeState | None:
        wanted = node_id.strip().lower()
        wanted_compact = wanted.replace(" ", "-").replace("_", "-")
        with self._lock:
            for node in self.nodes.values():
                aliases = {
                    node.node.lower(),
                    (node.name or node.node).lower(),
                    (node.name or node.node).lower().replace(" ", "-"),
                    (node.name or node.node).lower().replace(" ", "_"),
                }
                if wanted in aliases or wanted_compact in aliases:
                    return node
        return None

    def _find_component(self, node: NodeState, component_id: str) -> ComponentState | None:
        wanted = component_id.strip().lower()
        for component in node.components.values():
            if component.id.lower() == wanted:
                return component
        return None

    def _is_fresh(self, node: NodeState, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        if not node.online or node.last_ping_at <= 0:
            return False
        return (now - node.last_ping_at) <= self.broker.stale_after

    def _node_dict(self, node: NodeState) -> dict:
        now = time.time()
        return {
            "node": node.node,
            "name": node.name or node.node,
            "online": self._is_fresh(node, now),
            "last_ping_time": _iso(node.last_ping_at) if node.last_ping_at else None,
            "components": [
                {
                    "id": component.id,
                    "type": component.type,
                    "actions": list(component.actions),
                    "state": component.state,
                }
                for component in node.components.values()
            ],
        }

    def _log(self, direction: str, topic: str, payload: str) -> None:
        line = f"{_iso(time.time())}  {direction:<3}  {topic}  {payload}\n"
        try:
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
            with self._log_lock:
                with self._log_path.open("a", encoding="utf-8") as handle:
                    handle.write(line)
                    handle.flush()
        except OSError:
            pass

    def _sweep_loop(self) -> None:
        while not self._stop_sweeper.wait(0.25):
            now = time.time()
            with self._lock:
                for node in self.nodes.values():
                    if node.online and not self._is_fresh(node, now):
                        node.online = False
                        self._fail_pending(node.node)

    def _on_connect(
        self,
        client: mqtt.Client,
        userdata: object,
        flags: object,
        reason_code: object,
        properties: object = None,
    ) -> None:
        if getattr(reason_code, "is_failure", False):
            self._connected.clear()
            return
        client.subscribe([("hw/+/hello", 1), ("hw/+/events", 1)])
        self._connected.set()

    def _on_disconnect(
        self,
        client: mqtt.Client,
        userdata: object,
        disconnect_flags: object,
        reason_code: object,
        properties: object = None,
    ) -> None:
        self._connected.clear()

    def _on_message(
        self,
        client: mqtt.Client,
        userdata: object,
        message: mqtt.MQTTMessage,
    ) -> None:
        parsed = parse_topic(message.topic)
        if parsed is None:
            return
        node_id, kind = parsed
        payload = message.payload.decode("utf-8", errors="replace").strip()
        self._log("in", message.topic, payload)
        if kind == "hello":
            self._apply_hello(node_id, payload)
            return
        if kind == "events":
            self._apply_event(node_id, payload)

    def _touch(self, node: NodeState) -> None:
        node.last_ping_at = time.time()

    def _apply_hello(self, topic_node: str, payload: str) -> None:
        hello = parse_hello(payload)
        if hello is None:
            with self._lock:
                node = self.nodes.get(topic_node)
                if node is not None:
                    node.online = False
                    self._touch(node)
                    self._fail_pending(topic_node)
            return
        node_id = hello["node"] or topic_node
        with self._lock:
            node = self.nodes.get(node_id) or NodeState(node=node_id)
            was_online = node.online
            node.name = hello.get("name") or node.name or node_id
            node.online = hello["online"]
            self._touch(node)
            incoming = {c["id"]: c for c in hello["components"]}
            for component_id, raw in incoming.items():
                existing = node.components.get(component_id)
                if existing is None:
                    node.components[component_id] = ComponentState(
                        id=raw["id"],
                        type=raw["type"],
                        actions=list(raw["actions"]),
                    )
                else:
                    existing.type = raw["type"]
                    existing.actions = list(raw["actions"])
            for stale in list(node.components):
                if stale not in incoming and incoming:
                    del node.components[stale]
            self.nodes[node_id] = node
            if was_online and not node.online:
                self._fail_pending(node_id)

    def _fail_pending(self, node_id: str) -> None:
        wanted = node_id.lower()
        for pending in self._pending.values():
            if pending.node.lower() == wanted and not pending.done.is_set():
                pending.disconnected = True
                pending.done.set()

    def _apply_event(self, topic_node: str, payload: str) -> None:
        event = parse_event(payload)
        if event is None:
            return
        request_id = event["request_id"]
        now = time.monotonic()
        with self._lock:
            pending = self._pending.get(request_id)
            if pending is not None:
                event["t_ms"] = int((now - pending.started) * 1000)
                pending.events.append(event)
                if event["event"] == EVENT_MSG_RECEIVED:
                    pending.ack.set()
                if event["event"] == EVENT_ACTION_END:
                    pending.end_event = event
                    pending.done.set()
            node_id = event["node"] or topic_node
            node = self.nodes.get(node_id)
            if node is not None:
                node.online = True
                self._touch(node)
                if event["event"] == EVENT_ACTION_END and event.get("state"):
                    component = node.components.get(event["component"])
                    if component is not None:
                        component.state = event["state"]
