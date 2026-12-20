"""Tests for the injected Redis shared-world broker adapter."""
import asyncio
import unittest

from realtime_protocol import encode_world_event
from redis_world_broker import RedisBrokerError, RedisWorldBroker


class FakePubSub:
    def __init__(self, messages):
        self.messages = messages
        self.subscribed = []
        self.unsubscribed = []
        self.closed = False

    async def subscribe(self, channel):
        self.subscribed.append(channel)

    async def unsubscribe(self, channel):
        self.unsubscribed.append(channel)

    async def listen(self):
        for message in self.messages:
            yield message

    async def aclose(self):
        self.closed = True


class StreamingPubSub(FakePubSub):
    def __init__(self):
        self.messages = asyncio.Queue()
        self.subscribed = []
        self.unsubscribed = []
        self.closed = False

    async def listen(self):
        while True:
            message = await self.messages.get()
            if message is None:
                return
            yield message


class FakeRedis:
    def __init__(self, messages=()):
        self.messages = list(messages)
        self.published = []
        self.pubsub_instance = None

    async def publish(self, channel, payload):
        self.published.append((channel, payload))
        return 2

    def pubsub(self):
        self.pubsub_instance = FakePubSub(self.messages)
        return self.pubsub_instance


class StreamingRedis(FakeRedis):
    def __init__(self):
        super().__init__()
        self.instances = []
        self.closed = False

    async def aclose(self):
        self.closed = True

    def pubsub(self):
        instance = StreamingPubSub()
        self.instances.append(instance)
        self.pubsub_instance = instance
        return instance


class FailingPubSub(StreamingPubSub):
    async def listen(self):
        raise ConnectionError("simulated Redis disconnect")
        yield b""


class RecoveringRedis(StreamingRedis):
    def __init__(self):
        super().__init__()
        self.calls = 0

    def pubsub(self):
        self.calls += 1
        if self.calls == 1:
            instance = FailingPubSub()
            self.instances.append(instance)
            self.pubsub_instance = instance
            return instance
        return super().pubsub()


class RedisWorldBrokerTests(unittest.TestCase):
    def test_publish_validates_event_and_routes_by_world(self):
        async def run():
            redis = FakeRedis()
            broker = RedisWorldBroker(redis)
            raw = encode_world_event("ethiopia-public-ocean", 8, "fish_moved", {"x": 0.2})
            self.assertEqual(await broker.publish(raw), 2)
            self.assertEqual(
                redis.published,
                [("ethiopia-fish:world:ethiopia-public-ocean", raw)],
            )
        asyncio.run(run())

    def test_publish_rejects_invalid_world_before_redis(self):
        async def run():
            redis = FakeRedis()
            broker = RedisWorldBroker(redis)
            raw = encode_world_event("bad world id", 1, "snapshot", {})
            with self.assertRaises(RedisBrokerError):
                await broker.publish(raw)
            self.assertEqual(redis.published, [])
        asyncio.run(run())

    def test_listen_filters_control_messages_and_closes_subscription(self):
        async def run():
            raw = encode_world_event("ocean", 4, "fish_moved", {"x": 0.4})
            redis = FakeRedis([
                {"type": "subscribe", "data": 1},
                {"type": "message", "data": raw},
            ])
            broker = RedisWorldBroker(redis)
            received = [item async for item in broker.listen("ocean")]
            self.assertEqual(received, [raw])
            self.assertEqual(redis.pubsub_instance.subscribed, ["ethiopia-fish:world:ocean"])
            self.assertEqual(redis.pubsub_instance.unsubscribed, ["ethiopia-fish:world:ocean"])
            self.assertTrue(redis.pubsub_instance.closed)
        asyncio.run(run())

    def test_multiple_local_listeners_share_one_redis_subscription(self):
        async def run():
            redis = StreamingRedis()
            broker = RedisWorldBroker(redis)
            first = broker.listen("ocean")
            second = broker.listen("ocean")
            first_task = asyncio.create_task(anext(first))
            second_task = asyncio.create_task(anext(second))
            for _ in range(20):
                if redis.instances and redis.instances[0].subscribed:
                    break
                await asyncio.sleep(0)
            self.assertEqual(len(redis.instances), 1)
            raw = encode_world_event("ocean", 1, "fish_moved", {"x": 0.4})
            await redis.instances[0].messages.put({"type": "message", "data": raw})
            self.assertEqual(await asyncio.wait_for(first_task, 1), raw)
            self.assertEqual(await asyncio.wait_for(second_task, 1), raw)
            await first.aclose()
            await second.aclose()
            self.assertEqual(len(redis.instances), 1)
            self.assertTrue(redis.instances[0].closed)
        asyncio.run(run())

    def test_slow_subscriber_is_evicted_without_blocking_fanout(self):
        async def run():
            redis = StreamingRedis()
            broker = RedisWorldBroker(redis)
            listener = broker.listen("ocean")
            first_task = asyncio.create_task(anext(listener))
            for _ in range(20):
                if redis.instances and redis.instances[0].subscribed:
                    break
                await asyncio.sleep(0)
            pubsub = redis.instances[0]
            for sequence in range(1, 130):
                raw = encode_world_event("ocean", sequence, "fish_moved", {"x": sequence / 130})
                await pubsub.messages.put({"type": "message", "data": raw})
            with self.assertRaises(RedisBrokerError):
                await asyncio.wait_for(first_task, 1)
            await listener.aclose()
            self.assertTrue(pubsub.closed)
        asyncio.run(run())

    def test_new_listener_recovers_after_previous_redis_subscription_fails(self):
        async def run():
            redis = RecoveringRedis()
            broker = RedisWorldBroker(redis)

            with self.assertRaises(RedisBrokerError):
                _ = [item async for item in broker.listen("ocean")]

            listener = broker.listen("ocean")
            event_task = asyncio.create_task(anext(listener))
            for _ in range(20):
                if len(redis.instances) == 2 and redis.instances[1].subscribed:
                    break
                await asyncio.sleep(0)
            raw = encode_world_event("ocean", 1, "fish_moved", {"x": 0.3})
            await redis.instances[1].messages.put({"type": "message", "data": raw})
            self.assertEqual(await asyncio.wait_for(event_task, 1), raw)
            await listener.aclose()
            self.assertEqual(redis.calls, 2)
            self.assertTrue(redis.instances[0].closed)
            self.assertTrue(redis.instances[1].closed)

        asyncio.run(run())

    def test_aclose_closes_underlying_redis_client(self):
        class ClosableRedis:
            def __init__(self):
                self.closed = False

            async def aclose(self):
                self.closed = True

        async def run():
            redis = ClosableRedis()
            broker = RedisWorldBroker(redis)
            await broker.aclose()
            await broker.aclose()
            self.assertTrue(redis.closed)

        asyncio.run(run())

    def test_closed_broker_rejects_new_publish_and_listeners(self):
        async def run():
            redis = StreamingRedis()
            broker = RedisWorldBroker(redis)
            await broker.aclose()
            raw = encode_world_event("ocean", 1, "fish_moved", {"x": 0.2})
            with self.assertRaisesRegex(RedisBrokerError, "broker is closed"):
                await broker.publish(raw)
            with self.assertRaisesRegex(RedisBrokerError, "broker is closed"):
                await anext(broker.listen("ocean"))
            self.assertEqual(redis.instances, [])
            self.assertTrue(redis.closed)

        asyncio.run(run())

    def test_aclose_stops_active_listeners_and_closes_redis(self):
        async def run():
            redis = StreamingRedis()
            broker = RedisWorldBroker(redis)
            listener = broker.listen("ocean")
            pending = asyncio.create_task(anext(listener))
            for _ in range(20):
                if redis.instances and redis.instances[0].subscribed:
                    break
                await asyncio.sleep(0)
            self.assertEqual(len(redis.instances), 1)
            await broker.aclose()
            with self.assertRaises(StopAsyncIteration):
                await asyncio.wait_for(pending, 1)
            self.assertTrue(redis.instances[0].closed)
            self.assertTrue(redis.closed)
            await listener.aclose()

        asyncio.run(run())

    def test_listen_rejects_cross_world_message_and_still_closes(self):
        async def run():
            raw = encode_world_event("other", 4, "fish_moved", {"x": 0.4})
            redis = FakeRedis([{"type": "message", "data": raw}])
            broker = RedisWorldBroker(redis)
            with self.assertRaises(RedisBrokerError):
                _ = [item async for item in broker.listen("ocean")]
            self.assertTrue(redis.pubsub_instance.closed)
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
