"""Unit tests for bounded transactional outbox publishing."""
import asyncio
import unittest
from unittest.mock import patch

from postgres_outbox_dispatcher import PostgresOutboxDispatcher


class OutboxPublishTimeoutTests(unittest.IsolatedAsyncioTestCase):
    async def test_stalled_publish_times_out_and_releases_event_for_retry(self):
        dispatcher = PostgresOutboxDispatcher(
            lambda: None,
            lambda raw: None,
            lease_seconds=5,
            publish_timeout=0.1,
        )
        row = {
            "outbox_id": 17,
            "event_id": "event-17",
            "world_id": "test-world",
            "sequence": 1,
            "event_type": "fish_moved",
            "payload": {"dt": 0.1, "moved_fish": 0},
            "attempts": 1,
            "lease_token": "lease-17",
        }
        dispatcher._claim = lambda: [row]
        dispatcher._renew = lambda outbox_id, lease_token: True
        acknowledged = []
        retried = []

        async def stalled_publish(raw):
            await asyncio.Event().wait()

        dispatcher.publish = stalled_publish
        dispatcher._ack = lambda *args: acknowledged.append(args)
        dispatcher._retry = lambda *args: retried.append(args)

        result = await asyncio.wait_for(dispatcher.dispatch_once(), timeout=1)

        self.assertEqual(result, {"claimed": 1, "published": 0, "failed": 1})
        self.assertEqual(acknowledged, [])
        self.assertEqual(len(retried), 1)
        self.assertEqual(retried[0][:3], (17, "lease-17", 1))
        self.assertIsInstance(retried[0][3], asyncio.TimeoutError)

    async def test_publish_timeout_must_be_shorter_than_lease(self):
        for value in (0, -1, 5, 6, True, float("inf")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                PostgresOutboxDispatcher(
                    lambda: None,
                    lambda raw: None,
                    lease_seconds=5,
                    publish_timeout=value,
                )


if __name__ == "__main__":
    unittest.main()
