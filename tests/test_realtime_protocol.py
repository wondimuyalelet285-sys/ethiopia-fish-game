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

    def test_rejects_boolean_sequence(self):
        with self.assertRaises(InvalidWorldEvent):
            encode_world_event("world", True, "snapshot", {})

    def test_rejects_unknown_event_type(self):
        with self.assertRaises(InvalidWorldEvent):
            encode_world_event("world", 1, "arbitrary", {})

    def test_rejects_non_finite_json_values(self):
        with self.assertRaises(InvalidWorldEvent):
            encode_world_event("world", 1, "snapshot", {"x": float("nan")})

    def test_rejects_extra_envelope_fields(self):
        with self.assertRaises(InvalidWorldEvent):
            decode_world_event(
                '{"v":1,"world_id":"w","sequence":1,"type":"snapshot","payload":{},"extra":1}'
            )

    def test_rejects_oversized_event(self):
        with self.assertRaises(InvalidWorldEvent):
            decode_world_event(b" " * (MAX_EVENT_BYTES + 1))


if __name__ == "__main__":
    unittest.main()
