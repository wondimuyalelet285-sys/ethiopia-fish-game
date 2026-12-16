"""Unit tests for the transport-neutral realtime event envelope."""
import unittest

from realtime_protocol import (
    MAX_EVENT_BYTES,
    InvalidWorldEvent,
    decode_world_event,
    encode_world_event,
)


class RealtimeProtocolTests(unittest.TestCase):
    def test_round_trip(self):
        raw = encode_world_event(
            "ethiopia-public-ocean", 42, "fish_moved", {"fish_id": "f-1", "x": 0.4}
        )
        event = decode_world_event(raw)
        self.assertEqual(event["sequence"], 42)
        self.assertEqual(event["world_id"], "ethiopia-public-ocean")
        self.assertEqual(event["payload"]["x"], 0.4)

    def test_fish_spawned_event_round_trip(self):
        raw = encode_world_event(
            "ethiopia-public-ocean", 43, "fish_spawned",
            {"entities": [{"fish_id": "f-2", "entity_type": "golden_fish", "reward": 80}]},
        )
        event = decode_world_event(raw)
        self.assertEqual(event["type"], "fish_spawned")
        self.assertEqual(event["payload"]["entities"][0]["entity_type"], "golden_fish")

    def test_rejects_boolean_sequence(self):
        with self.assertRaises(InvalidWorldEvent):
            encode_world_event("world", True, "snapshot", {})

    def test_rejects_unknown_or_non_string_event_type(self):
        for event_type in ("arbitrary", ["snapshot"], {"type": "snapshot"}):
            with self.subTest(event_type=event_type):
                with self.assertRaises(InvalidWorldEvent):
                    encode_world_event("world", 1, event_type, {})

    def test_rejects_non_finite_json_values(self):
        with self.assertRaises(InvalidWorldEvent):
            encode_world_event("world", 1, "snapshot", {"x": float("nan")})

    def test_rejects_extra_envelope_fields(self):
        with self.assertRaises(InvalidWorldEvent):
            decode_world_event(
                '{"v":1,"world_id":"w","sequence":1,"type":"snapshot","payload":{},"extra":1}'
            )

    def test_rejects_non_string_event_type_in_input(self):
        with self.assertRaises(InvalidWorldEvent):
            decode_world_event(
                '{"v":1,"world_id":"w","sequence":1,"type":[],"payload":{}}'
            )

    def test_rejects_non_standard_json_constants(self):
        for value in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(value=value), self.assertRaises(InvalidWorldEvent):
                decode_world_event(
                    '{"v":1,"world_id":"w","sequence":1,"type":"snapshot","payload":{"x":' + value + '}}'
                )

    def test_rejects_duplicate_json_keys(self):
        with self.assertRaises(InvalidWorldEvent):
            decode_world_event(
                '{"v":1,"world_id":"w","sequence":1,"type":"snapshot","payload":{},"sequence":2}'
            )

    def test_rejects_oversized_event(self):
        with self.assertRaises(InvalidWorldEvent):
            decode_world_event(b" " * (MAX_EVENT_BYTES + 1))


if __name__ == "__main__":
    unittest.main()
