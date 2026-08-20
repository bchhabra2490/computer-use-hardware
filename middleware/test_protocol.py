from __future__ import annotations

import json
import unittest

import protocol


class ProtocolTests(unittest.TestCase):
    def test_topics(self) -> None:
        self.assertEqual(protocol.hello_topic("office"), "hw/office/hello")
        self.assertEqual(protocol.command_topic("office"), "hw/office/command")
        self.assertEqual(protocol.events_topic("office"), "hw/office/events")
        self.assertEqual(protocol.parse_topic("hw/office/events"), ("office", "events"))
        self.assertIsNone(protocol.parse_topic("hardware/lamp/command"))

    def test_command_payload(self) -> None:
        payload = json.loads(protocol.make_command("abc123", "lamp", "ON"))
        self.assertEqual(
            payload,
            {"v": 1, "request_id": "abc123", "component": "lamp", "action": "on"},
        )
        with self.assertRaises(ValueError):
            protocol.make_command("x", "lamp", "blink")

    def test_parse_hello(self) -> None:
        hello = protocol.parse_hello(
            json.dumps(
                {
                    "v": 1,
                    "event": "hello",
                    "node": "office",
                    "name": "Office board",
                    "online": True,
                    "components": [
                        {"id": "lamp", "type": "relay", "actions": ["on", "off"]},
                        {"id": "fan", "type": "relay"},
                    ],
                }
            )
        )
        self.assertIsNotNone(hello)
        self.assertEqual(hello["node"], "office")
        self.assertEqual(hello["name"], "Office board")
        self.assertTrue(hello["online"])
        self.assertEqual([c["id"] for c in hello["components"]], ["lamp", "fan"])
        offline = protocol.parse_hello(
            '{"v":1,"event":"hello","node":"office","online":false,"components":[]}'
        )
        self.assertFalse(offline["online"])
        self.assertEqual(offline["name"], "office")

    def test_parse_event(self) -> None:
        received = protocol.parse_event(
            '{"v":1,"request_id":"abc","node":"lamp","component":"lamp","event":"msg_received","t":"2026-08-20T09:08:45.123Z","uptime_ms":4120}'
        )
        self.assertEqual(received["event"], "msg_received")
        self.assertEqual(received["t"], "2026-08-20T09:08:45.123Z")
        self.assertEqual(received["uptime_ms"], 4120)
        ended = protocol.parse_event(
            '{"event":"action_end","request_id":"abc","result":"action_success","state":"on"}'
        )
        self.assertEqual(ended["result"], "action_success")
        self.assertIsNone(protocol.parse_event('{"event":"action_end"}'))
        self.assertIsNone(protocol.parse_event("not-json"))


if __name__ == "__main__":
    unittest.main()
