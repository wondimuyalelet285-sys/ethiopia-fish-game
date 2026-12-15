"""End-to-end PostgreSQL outbox -> Redis Pub/Sub integration test."""
import asyncio
import os
import uuid
import unittest

import psycopg

from postgres_outbox_dispatcher import PostgresOutboxDispatcher
from realtime_protocol import decode_world_event
from redis_world_broker import RedisWorldBroker

DATABASE_URL = os.getenv("TEST_DATABASE_URL")
REDIS_URL = os.getenv("TEST_REDIS_URL")


@unittest.skipUnless(DATABASE_URL and REDIS_URL, "PostgreSQL and Redis test URLs are required")
class PostgresOutboxRedisIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from redis.asyncio import Redis
        self.world = "e2e-" + uuid.uuid4().hex
        self.event_id = str(uuid.uuid4())
        self.connect = lambda: psycopg.connect(DATABASE_URL)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("INSERT INTO game_worlds(world_id) VALUES (%s)", (self.world,))
            cur.execute(
                """INSERT INTO world_event_outbox
                   (event_id, world_id, sequence, event_type, payload)
                   VALUES (%s, %s, 1, 'shot_resolved', %s::jsonb)""",
                (self.event_id, self.world, '{"hit":true,"amount":2,"reward":5,"fish_id":null}'),
            )
        self.redis = Redis.from_url(REDIS_URL, decode_responses=False)
        await self.redis.ping()
        self.broker = RedisWorldBroker(self.redis)

    async def asyncTearDown(self):
        await self.redis.aclose()
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM world_event_outbox WHERE world_id=%s", (self.world,))
            cur.execute("DELETE FROM game_worlds WHERE world_id=%s", (self.world,))

    async def test_postgres_outbox_dispatches_to_redis_subscriber(self):
        listener = self.broker.listen(self.world)
        receive = asyncio.create_task(anext(listener))
        channel = "ethiopia-fish:world:" + self.world
        try:
            for _ in range(150):
                counts = await self.redis.pubsub_numsub(channel)
                if counts and int(counts[0][1]) > 0:
                    break
                await asyncio.sleep(0.02)
            else:
                self.fail("Redis subscription was not established")

            dispatcher = PostgresOutboxDispatcher(self.connect, self.broker.publish)
            result = await dispatcher.dispatch_once()
            self.assertEqual(result, {"claimed": 1, "published": 1, "failed": 0})

            raw = await asyncio.wait_for(receive, timeout=3)
            event = decode_world_event(raw)
            self.assertEqual(event["world_id"], self.world)
            self.assertEqual(event["sequence"], 1)
            self.assertEqual(event["type"], "shot_resolved")
            self.assertEqual(event["payload"]["reward"], 5)

            with self.connect() as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT published_at FROM world_event_outbox WHERE event_id=%s",
                    (self.event_id,),
                )
                self.assertIsNotNone(cur.fetchone()[0])
        finally:
            if not receive.done():
                receive.cancel()
            await asyncio.gather(receive, return_exceptions=True)
            await listener.aclose()


if __name__ == "__main__":
    unittest.main()
