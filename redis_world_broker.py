"""Async Redis Pub/Sub adapter with one subscription per world per process."""
from __future__ import annotations

import asyncio
import re
from typing import Any, AsyncIterator

from realtime_protocol import decode_world_event

_WORLD_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
_STOP = object()


class RedisBrokerError(ValueError):
    """Raised for invalid world routing or broker payloads."""


class _WorldSubscription:
    def __init__(self, pubsub: Any):
        self.pubsub = pubsub
        self.ready = asyncio.Event()
        self.subscribers: set[asyncio.Queue] = set()
        self.error: Exception | None = None
        self.task: asyncio.Task | None = None


class RedisWorldBroker:
    def __init__(self, redis: Any, channel_prefix: str = "ethiopia-fish:world:"):
        if not isinstance(channel_prefix, str) or not channel_prefix or len(channel_prefix) > 128:
            raise RedisBrokerError("invalid channel prefix")
        self.redis = redis
        self.channel_prefix = channel_prefix
        self._subscriptions: dict[str, _WorldSubscription] = {}
        self._lock = asyncio.Lock()
        self._closed = False

    async def aclose(self) -> None:
        """Close subscriptions and the underlying async Redis client."""
        async with self._lock:
            if self._closed:
                return
            self._closed = True
            states = list(self._subscriptions.values())
            self._subscriptions.clear()
            tasks = []
            for state in states:
                task = state.task
                if task is not None and not task.done():
                    task.cancel()
                    tasks.append(task)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        close = getattr(self.redis, "aclose", None) or getattr(self.redis, "close", None)
        if close is not None:
            result = close()
            if hasattr(result, "__await__"):
                await result

    def _channel(self, world_id: str) -> str:
        if not isinstance(world_id, str) or not _WORLD_ID.fullmatch(world_id):
            raise RedisBrokerError("invalid world_id for Redis channel")
        return self.channel_prefix + world_id

    async def publish(self, raw_event: bytes | str) -> int:
        event = decode_world_event(raw_event)
        channel = self._channel(event["world_id"])
        payload = raw_event.encode("utf-8") if isinstance(raw_event, str) else raw_event
        async with self._lock:
            if self._closed:
                raise RedisBrokerError("Redis world broker is closed")
            return int(await self.redis.publish(channel, payload))

    async def _pump(self, world_id: str, state: _WorldSubscription) -> None:
        channel = self._channel(world_id)
        try:
            await state.pubsub.subscribe(channel)
            state.ready.set()
            async for message in state.pubsub.listen():
                if not isinstance(message, dict) or message.get("type") != "message":
                    continue
                data = message.get("data")
                event = decode_world_event(data)
                if event["world_id"] != world_id:
                    raise RedisBrokerError("received event for a different world")
                payload = data.encode("utf-8") if isinstance(data, str) else data
                for queue in tuple(state.subscribers):
                    try:
                        queue.put_nowait(payload)
                    except asyncio.QueueFull:
                        # Evict only the slow local subscriber; never block fan-out.
                        while not queue.empty():
                            try:
                                queue.get_nowait()
                            except asyncio.QueueEmpty:
                                break
                        queue.put_nowait(RedisBrokerError("realtime subscriber fell behind"))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            state.error = exc if isinstance(exc, RedisBrokerError) else RedisBrokerError("Redis subscription failed")
        finally:
            state.ready.set()
            for queue in tuple(state.subscribers):
                try:
                    queue.put_nowait(_STOP if state.error is None else state.error)
                except asyncio.QueueFull:
                    while not queue.empty():
                        try:
                            queue.get_nowait()
                        except asyncio.QueueEmpty:
                            break
                    queue.put_nowait(_STOP if state.error is None else state.error)
            try:
                await state.pubsub.unsubscribe(channel)
            except Exception:
                pass
            close = getattr(state.pubsub, "aclose", None) or getattr(state.pubsub, "close", None)
            if close is not None:
                try:
                    result = close()
                    if hasattr(result, "__await__"):
                        await result
                except Exception:
                    pass

    async def listen(
        self, world_id: str, *, ready: asyncio.Event | None = None
    ) -> AsyncIterator[bytes]:
        channel = self._channel(world_id)
        queue: asyncio.Queue = asyncio.Queue(maxsize=128)
        async with self._lock:
            if self._closed:
                raise RedisBrokerError("Redis world broker is closed")
            state = self._subscriptions.get(world_id)
            if state is None or (state.task is not None and state.task.done()):
                state = _WorldSubscription(self.redis.pubsub())
                self._subscriptions[world_id] = state
                state.task = asyncio.create_task(self._pump(world_id, state))
            state.subscribers.add(queue)
        try:
            await asyncio.wait_for(state.ready.wait(), timeout=5)
            if state.error is not None:
                raise state.error
            if ready is not None:
                ready.set()
            while True:
                item = await queue.get()
                if item is _STOP:
                    return
                if isinstance(item, Exception):
                    raise item
                yield item
        finally:
            task = None
            async with self._lock:
                state.subscribers.discard(queue)
                if not state.subscribers and self._subscriptions.get(world_id) is state:
                    self._subscriptions.pop(world_id, None)
                    task = state.task
                    if task is not None and not task.done():
                        task.cancel()
                    else:
                        task = None
            if task is not None:
                await asyncio.gather(task, return_exceptions=True)
