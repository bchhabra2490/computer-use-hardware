from __future__ import annotations

import json
import threading
import time
import unittest
import uuid

import paho.mqtt.client as mqtt

from config import load_broker
from mqtt_bus import MqttBus
from protocol import command_topic, events_topic, hello_topic


class HandshakeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.node = f"test-{uuid.uuid4().hex[:6]}"
        self.broker = load_broker()
        self.bus = MqttBus(self.broker)
        self.bus.start()
        if not self.bus.wait_ready(4.0):
            self.bus.stop()
            self.skipTest("MQTT broker is not running")
        self.fake = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"fake-{self.node}",
        )
        self.got: list[tuple[str, str]] = []
        self.fake.on_message = self._on_message
        self.fake.connect(self.broker.host, self.broker.port, 30)
        self.fake.subscribe(command_topic(self.node), 1)
        self.fake.loop_start()
        time.sleep(0.2)

    def tearDown(self) -> None:
        try:
            # Empty retained payload deletes the leftover hello from the broker.
            info = self.fake.publish(hello_topic(self.node), b"", qos=1, retain=True)
            info.wait_for_publish(timeout=2)
        except Exception:
            pass
        self.fake.loop_stop()
        self.fake.disconnect()
        self.bus.stop()

    def _on_message(self, client: mqtt.Client, userdata: object, message: mqtt.MQTTMessage) -> None:
        self.got.append((message.topic, message.payload.decode()))

    def _hello(self, online: bool = True) -> None:
        payload = json.dumps(
            {
                "v": 1,
                "event": "hello",
                "node": self.node,
                "online": online,
                "components": [{"id": "lamp", "type": "relay", "actions": ["on", "off"]}],
            }
        )
        self.fake.publish(hello_topic(self.node), payload, qos=1, retain=True)
        deadline = time.time() + 2
        while time.time() < deadline:
            info = self.bus.get(self.node)
            if info and info.get("online") is online:
                return
            time.sleep(0.05)
        self.fail("middleware did not see hello")

    def _reply_loop(self, fail: bool = False) -> None:
        deadline = time.time() + 6
        while time.time() < deadline:
            if self.got:
                _topic, payload = self.got[-1]
                data = json.loads(payload)
                request_id = data["request_id"]
                component = data["component"]
                self.fake.publish(
                    events_topic(self.node),
                    json.dumps(
                        {
                            "v": 1,
                            "request_id": request_id,
                            "node": self.node,
                            "component": component,
                            "event": "msg_received",
                        }
                    ),
                    qos=1,
                )
                time.sleep(0.05)
                end = {
                    "v": 1,
                    "request_id": request_id,
                    "node": self.node,
                    "component": component,
                    "event": "action_end",
                    "result": "action_failed" if fail else "action_success",
                    "state": data["action"],
                }
                if fail:
                    end["error"] = "relay_fault"
                self.fake.publish(events_topic(self.node), json.dumps(end), qos=1)
                return
            time.sleep(0.05)

    def test_list_after_hello(self) -> None:
        self._hello()
        snapshot = self.bus.snapshot()
        nodes = [n["node"] for n in snapshot["nodes"]]
        self.assertIn(self.node, nodes)
        info = self.bus.get(self.node)
        self.assertTrue(info["online"])
        self.assertIsNotNone(info["last_ping_time"])

    def test_stale_ping_marks_offline(self) -> None:
        self._hello()
        with self.bus._lock:
            node = self.bus.nodes[self.node]
            node.last_ping_at = time.time() - self.broker.stale_after - 0.1
        info = self.bus.get(self.node)
        self.assertFalse(info["online"])
        self.assertIsNotNone(info["last_ping_time"])

    def test_success_handshake(self) -> None:
        self._hello()
        worker = threading.Thread(target=self._reply_loop)
        worker.start()
        result = self.bus.control(self.node, "lamp", "on")
        worker.join(timeout=6)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["result"], "action_success")
        self.assertEqual([e["event"] for e in result["events"]], ["msg_received", "action_end"])
        status = self.bus.get(self.node, "lamp")
        self.assertEqual(status["component"]["state"], "on")

    def test_failed_handshake(self) -> None:
        self._hello()
        worker = threading.Thread(target=lambda: self._reply_loop(fail=True))
        worker.start()
        result = self.bus.control(self.node, "lamp", "on")
        worker.join(timeout=6)
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["result"], "action_failed")
        self.assertEqual(result["error"], "relay_fault")

    def test_ack_timeout(self) -> None:
        self._hello()
        result = self.bus.control(self.node, "lamp", "off")
        self.assertFalse(result["ok"])
        self.assertEqual(result["result"], "timeout")
        self.assertEqual(result["phase"], "waiting_for_ack")

    def test_unknown_node(self) -> None:
        result = self.bus.control("no-such-node", "lamp", "on")
        self.assertEqual(result["error"], "unknown_node")


if __name__ == "__main__":
    unittest.main()
