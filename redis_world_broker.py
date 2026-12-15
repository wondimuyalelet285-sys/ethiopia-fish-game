"""Async Redis Pub/Sub adapter for versioned shared-world events.

The adapter is deliberately dependency-injected and is not wired into the live
FastAPI application. Pass a configured redis.asyncio.Redis client from staging.
"""
from __future__ import annotations

import re
from typing import Any, AsyncIterator

from realtime_protocol import decode_world_event

_WORLD_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


class RedisBrokerError(ValueError):
    """Raised for invalid world routing or broker payloads."""


class RedisWorldBroker:
    def __init__(self, redis: Any, channel_prefix: str = "ethiopia-fish:world:"):
        if not isinstance(channel_prefix, str) or not channel_prefix or len(channel_prefix) > 128:
            raise RedisBrokerError("invalid channel prefix")
        self.redis = redis
        self.channel_prefix = channel_prefix

    def _channel(self, world_id: str) -> str:
        if not isinstance(world_id, str) or not _WORLD_ID.fullmatch(world_id):
            raise RedisBrokerError("invalid world_id for Redis channel")
        return self.channel_prefix + world_id

    async def publish(self, raw_event: bytes | str) -> int:
        event = decode_world_event(raw_event)
        channel = self._channel(event["world_id"])
        payload = raw_event.encode("utf-8") if isinstance(raw_event, str) else raw_event
        # Redis Pub/Sub is at-most-once. Callers must publish only committed
        # events and use an outbox/stream if crash-safe delivery is required.
        return int(await self.redis.publish(channel, payload))

    async def listen(self, world_id: str) -> AsyncIterator[bytes]:
        channel = self._channel(world_id)
        pubsub = self.redis.pubsub()
        try:
            await pubsub.subscribe(channel)
            async for message in pubsub.listen():
                if not isinstance(message, dict) or message.get("type") != "message":
                    continue
                data = message.get("data")
                event = decode_world_event(data)
                if event["world_id"] != world_id:
                    raise RedisBrokerError("received event for a different world")
                yield data.encode("utf-8") if isinstance(data, str) else data
        finally:
            try:
                await pubsub.unsubscribe(channel)
            finally:
                close = getattr(pubsub, "aclose", None) or getattr(pubsub, "close", None)
                if close is not None:
                    result = close()
                    if hasattr(result, "__await__"):
                        await result
