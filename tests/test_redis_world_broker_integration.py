"""Optional integration test against a real Redis server (TEST_REDIS_URL)."""
import asyncio
import os
import uuid
import unittest

from realtime_protocol import encode_world_event
from redis_world_broker import RedisWorldBroker

REDIS_URL = os.getenv("TEST_REDIS_URL")


@unittest.skipUnless(REDIS_URL, "TEST_REDIS_URL is not configured")
class RedisWorldBrokerIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from redis.asyncio import Redis
        self.redis = Redis.from_url(REDIS_URL, decode_responses=False)
        await self.redis.ping()
        self.broker = RedisWorldBroker(self.redis)
        self.world = "ci-" + uuid.uuid4().hex

    async def asyncTearDown(self):
        await self.redis.aclose()

    async def test_real_pubsub_delivers_world_event(self):
        listener = self.broker.listen(self.world)
        receive = asyncio.create_task(anext(listener))
        channel = "ethiopia-fish:world:" + self.world
        try:
            # Wait until Redis confirms the subscription before publishing.
            for _ in range(100):
                counts = await self.redis.pubsub_numsub(channel)
                if counts and int(counts[0][1]) > 0:
                    break
                await asyncio.sleep(0.02)
            else:
                self.fail("Redis subscription was not established")
            raw = encode_world_event(self.world, 17, "fish_moved", {"x": 0.7})
            await self.broker.publish(raw)
            received = await asyncio.wait_for(receive, timeout=3)
            self.assertEqual(received, raw)
        finally:
            if not receive.done():
                receive.cancel()
            await asyncio.gather(receive, return_exceptions=True)
            await listener.aclose()


if __name__ == "__main__":
    unittest.main()
