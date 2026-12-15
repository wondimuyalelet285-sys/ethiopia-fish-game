"""Tests for bounded local realtime fan-out."""
import asyncio
import unittest

from realtime_protocol import encode_world_event
from realtime_fanout import FanoutError, WorldFanout


class WorldFanoutTests(unittest.TestCase):
    def setUp(self):
        self.fanout = WorldFanout()

    def event(self, sequence, world="ocean"):
        return encode_world_event(world, sequence, "fish_moved", {"x": sequence / 10})

    def test_delivers_to_all_subscribers_in_same_world(self):
        a = self.fanout.subscribe("ocean", "a")
        b = self.fanout.subscribe("ocean", "b")
        other = self.fanout.subscribe("other", "c")
        raw = self.event(1)
        result = self.fanout.publish(raw)
        self.assertEqual(result.delivered, 2)
        self.assertEqual(a.get_nowait(), raw)
        self.assertEqual(b.get_nowait(), raw)
        self.assertTrue(other.empty())

    def test_slow_subscriber_is_evicted_without_blocking_others(self):
        slow = self.fanout.subscribe("ocean", "slow", max_queue=1)
        fast = self.fanout.subscribe("ocean", "fast", max_queue=2)
        self.fanout.publish(self.event(1))
        result = self.fanout.publish(self.event(2))
        self.assertEqual(result.delivered, 1)
        self.assertEqual(result.evicted_subscribers, ("slow",))
        self.assertEqual(fast.qsize(), 2)
        self.assertIs(self.fanout.unsubscribe("ocean", "slow"), False)

    def test_ignores_duplicate_or_old_sequence(self):
        queue = self.fanout.subscribe("ocean", "a")
        self.fanout.publish(self.event(5))
        duplicate = self.fanout.publish(self.event(5))
        old = self.fanout.publish(self.event(4))
        self.assertTrue(duplicate.duplicate)
        self.assertTrue(old.duplicate)
        self.assertEqual(queue.qsize(), 1)

    def test_rejects_duplicate_subscriber_and_bad_queue_limit(self):
        self.fanout.subscribe("ocean", "a")
        with self.assertRaises(FanoutError):
            self.fanout.subscribe("ocean", "a")
        with self.assertRaises(FanoutError):
            self.fanout.subscribe("ocean", "b", max_queue=0)

    def test_rejects_malformed_event(self):
        with self.assertRaises(ValueError):
            self.fanout.publish(b"not-json")


if __name__ == "__main__":
    unittest.main()
