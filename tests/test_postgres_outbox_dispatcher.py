"""Integration tests for durable PostgreSQL outbox delivery."""
import asyncio
import os
import unittest
import uuid

import psycopg

from postgres_outbox_dispatcher import PostgresOutboxDispatcher
from realtime_protocol import decode_world_event

DATABASE_URL = os.getenv("TEST_DATABASE_URL")


@unittest.skipUnless(DATABASE_URL, "TEST_DATABASE_URL is not configured")
class PostgresOutboxDispatcherTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.world = "outbox-test-" + str(uuid.uuid4())
        self.event_id = str(uuid.uuid4())
        self.connect = lambda: psycopg.connect(DATABASE_URL)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("INSERT INTO game_worlds(world_id) VALUES (%s)", (self.world,))
            cur.execute(
                """INSERT INTO world_event_outbox
                   (event_id, world_id, sequence, event_type, payload)
                   VALUES (%s, %s, 1, 'shot_resolved', %s::jsonb)""",
                (self.event_id, self.world, '{"hit":true,"amount":3,"reward":8,"fish_id":null}'),
            )

    def tearDown(self):
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM world_event_outbox WHERE world_id=%s", (self.world,))
            cur.execute("DELETE FROM game_worlds WHERE world_id=%s", (self.world,))

    async def test_dispatch_publishes_versioned_event_and_acknowledges(self):
        received = []

        async def publish(raw):
            received.append(decode_world_event(raw))

        dispatcher = PostgresOutboxDispatcher(self.connect, publish)
        result = await dispatcher.dispatch_once()
        self.assertEqual(result, {"claimed": 1, "published": 1, "failed": 0})
        self.assertEqual(received[0]["world_id"], self.world)
        self.assertEqual(received[0]["sequence"], 1)
        self.assertEqual(received[0]["type"], "shot_resolved")
        self.assertTrue(received[0]["payload"]["hit"])
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT published_at, attempts, lease_until FROM world_event_outbox WHERE event_id=%s",
                (self.event_id,),
            )
            published_at, attempts, lease_until = cur.fetchone()
        self.assertIsNotNone(published_at)
        self.assertEqual(attempts, 1)
        self.assertIsNone(lease_until)

    async def test_concurrent_dispatchers_do_not_claim_same_row(self):
        received = []

        async def publish(raw):
            await asyncio.sleep(0.05)
            received.append(decode_world_event(raw))

        first, second = await asyncio.gather(
            PostgresOutboxDispatcher(self.connect, publish).dispatch_once(),
            PostgresOutboxDispatcher(self.connect, publish).dispatch_once(),
        )
        self.assertEqual(first["published"] + second["published"], 1)
        self.assertEqual(len(received), 1)

    async def test_later_sequence_waits_for_earlier_leased_event(self):
        later_event_id = str(uuid.uuid4())
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """INSERT INTO world_event_outbox
                   (event_id, world_id, sequence, event_type, payload)
                   VALUES (%s, %s, 2, 'fish_moved', %s::jsonb)""",
                (later_event_id, self.world, '{"dt":0.1,"moved_fish":1}'),
            )
            # Simulate another worker holding sequence 1. Sequence 2 must not
            # bypass it, even though sequence 2 itself is available.
            cur.execute(
                """UPDATE world_event_outbox
                   SET lease_until=NOW()+INTERVAL '20 seconds'
                   WHERE event_id=%s""",
                (self.event_id,),
            )

        received = []

        async def publish(raw):
            received.append(decode_world_event(raw))

        dispatcher = PostgresOutboxDispatcher(self.connect, publish)
        blocked = await dispatcher.dispatch_once()
        self.assertEqual(blocked, {"claimed": 0, "published": 0, "failed": 0})
        self.assertEqual(received, [])

        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """UPDATE world_event_outbox
                   SET published_at=NOW(), lease_until=NULL
                   WHERE event_id=%s""",
                (self.event_id,),
            )

        delivered = await dispatcher.dispatch_once()
        self.assertEqual(delivered, {"claimed": 1, "published": 1, "failed": 0})
        self.assertEqual([event["sequence"] for event in received], [2])

    async def test_stale_lease_owner_cannot_ack_or_retry_reclaimed_event(self):
        dispatcher = PostgresOutboxDispatcher(self.connect, lambda raw: None)
        claimed = dispatcher._claim()
        self.assertEqual(len(claimed), 1)
        stale_token = claimed[0]["lease_token"]
        current_token = uuid.uuid4()

        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """UPDATE world_event_outbox
                   SET lease_token=%s, lease_until=NOW()+INTERVAL '20 seconds'
                   WHERE event_id=%s""",
                (current_token, self.event_id),
            )

        # The former owner has finished late. Its fencing token must not
        # acknowledge the event or clear the newer owner's lease/backoff.
        dispatcher._ack(claimed[0]["outbox_id"], stale_token)
        dispatcher._retry(
            claimed[0]["outbox_id"], stale_token, claimed[0]["attempts"],
            ConnectionError("stale worker"),
        )

        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT published_at, lease_token, lease_until
                   FROM world_event_outbox WHERE event_id=%s""",
                (self.event_id,),
            )
            published_at, lease_token, lease_until = cur.fetchone()
        self.assertIsNone(published_at)
        self.assertEqual(lease_token, current_token)
        self.assertIsNotNone(lease_until)

    async def test_reclaimed_event_is_not_published_by_stale_batch_owner(self):
        dispatcher = PostgresOutboxDispatcher(self.connect, lambda raw: None)
        claimed = dispatcher._claim()
        self.assertEqual(len(claimed), 1)
        stale_token = claimed[0]["lease_token"]
        replacement_token = uuid.uuid4()

        # Simulate lease expiry and a different worker reclaiming this row.
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """UPDATE world_event_outbox
                   SET lease_token=%s, lease_until=NOW()+INTERVAL '20 seconds'
                   WHERE event_id=%s""",
                (replacement_token, self.event_id),
            )

        published = []

        async def publish(raw):
            published.append(raw)

        dispatcher.publish = publish
        dispatcher._claim = lambda: [{**claimed[0], "lease_token": stale_token}]
        result = await dispatcher.dispatch_once()

        self.assertEqual(result, {"claimed": 1, "published": 0, "failed": 1})
        self.assertEqual(published, [])
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT lease_token, published_at FROM world_event_outbox WHERE event_id=%s",
                (self.event_id,),
            )
            lease_token, published_at = cur.fetchone()
        self.assertEqual(lease_token, replacement_token)
        self.assertIsNone(published_at)

    async def test_timed_out_publish_is_retried_without_losing_event(self):
        async def slow_publish(raw):
            await asyncio.sleep(0.3)

        dispatcher = PostgresOutboxDispatcher(
            self.connect, slow_publish, publish_timeout=0.1
        )
        result = await dispatcher.dispatch_once()
        self.assertEqual(result, {"claimed": 1, "published": 0, "failed": 1})

        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT published_at, attempts, lease_until, last_error "
                "FROM world_event_outbox WHERE event_id=%s",
                (self.event_id,),
            )
            published_at, attempts, lease_until, last_error = cur.fetchone()
            cur.execute(
                "UPDATE world_event_outbox SET available_at=NOW()-INTERVAL '1 second' "
                "WHERE event_id=%s",
                (self.event_id,),
            )
        self.assertIsNone(published_at)
        self.assertEqual(attempts, 1)
        self.assertIsNone(lease_until)
        self.assertEqual(last_error, "TimeoutError")

        delivered = []

        async def retry_publish(raw):
            delivered.append(decode_world_event(raw))

        retried = await PostgresOutboxDispatcher(
            self.connect, retry_publish
        ).dispatch_once()
        self.assertEqual(retried, {"claimed": 1, "published": 1, "failed": 0})
        self.assertEqual(len(delivered), 1)
        self.assertEqual(delivered[0]["sequence"], 1)

    async def test_failed_publish_is_retried_without_losing_event(self):
        async def fail_publish(raw):
            raise ConnectionError("do not persist arbitrary exception text")

        failed = PostgresOutboxDispatcher(self.connect, fail_publish)
        result = await failed.dispatch_once()
        self.assertEqual(result, {"claimed": 1, "published": 0, "failed": 1})
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT published_at, attempts, lease_until, last_error FROM world_event_outbox WHERE event_id=%s",
                (self.event_id,),
            )
            published_at, attempts, lease_until, last_error = cur.fetchone()
            cur.execute(
                "UPDATE world_event_outbox SET available_at=NOW()-INTERVAL '1 second' WHERE event_id=%s",
                (self.event_id,),
            )
        self.assertIsNone(published_at)
        self.assertEqual(attempts, 1)
        self.assertIsNone(lease_until)
        self.assertEqual(last_error, "ConnectionError")

        delivered = []

        async def succeed(raw):
            delivered.append(decode_world_event(raw))

        retried = await PostgresOutboxDispatcher(self.connect, succeed).dispatch_once()
        self.assertEqual(retried, {"claimed": 1, "published": 1, "failed": 0})
        self.assertEqual(len(delivered), 1)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT published_at, attempts FROM world_event_outbox WHERE event_id=%s",
                (self.event_id,),
            )
            published_at, attempts = cur.fetchone()
        self.assertIsNotNone(published_at)
        self.assertEqual(attempts, 2)


if __name__ == "__main__":
    unittest.main()
