"""Bounded in-process fan-out primitive for a single gateway process.

This is a testable building block, not a distributed broker. Each gateway
instance needs its own Redis/NATS subscription and must use the same event
envelope; this class only fans received events to local WebSocket handlers.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Dict

from realtime_protocol import decode_world_event


@dataclass(frozen=True)
class PublishResult:
    delivered: int
    evicted_subscribers: tuple[str, ...]
    duplicate: bool = False


class FanoutError(ValueError):
    """Raised for invalid subscription or event routing."""


class WorldFanout:
    def __init__(self) -> None:
        self._subscribers: Dict[str, Dict[str, asyncio.Queue[bytes]]] = {}
        self._last_sequence: Dict[str, int] = {}

    def subscribe(
        self, world_id: str, subscriber_id: str, *, max_queue: int = 128
    ) -> asyncio.Queue[bytes]:
        if not isinstance(world_id, str) or not world_id or len(world_id) > 128:
            raise FanoutError("invalid world_id")
        if not isinstance(subscriber_id, str) or not subscriber_id or len(subscriber_id) > 128:
            raise FanoutError("invalid subscriber_id")
        if type(max_queue) is not int or not 1 <= max_queue <= 4096:
            raise FanoutError("max_queue must be between 1 and 4096")
        subscribers = self._subscribers.setdefault(world_id, {})
        if subscriber_id in subscribers:
            raise FanoutError("subscriber already exists in this world")
        queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=max_queue)
        subscribers[subscriber_id] = queue
        return queue

    def unsubscribe(self, world_id: str, subscriber_id: str) -> bool:
        subscribers = self._subscribers.get(world_id)
        if not subscribers or subscriber_id not in subscribers:
            return False
        del subscribers[subscriber_id]
        if not subscribers:
            self._subscribers.pop(world_id, None)
        return True

    def publish(self, raw_event: bytes | str) -> PublishResult:
        event = decode_world_event(raw_event)
        world_id = event["world_id"]
        sequence = event["sequence"]
        previous = self._last_sequence.get(world_id)
        if previous is not None and sequence <= previous:
            return PublishResult(delivered=0, evicted_subscribers=(), duplicate=True)

        delivered = 0
        evicted = []
        for subscriber_id, queue in tuple(self._subscribers.get(world_id, {}).items()):
            try:
                queue.put_nowait(raw_event.encode("utf-8") if isinstance(raw_event, str) else raw_event)
                delivered += 1
            except asyncio.QueueFull:
                # A slow client must not block the shared simulation or other clients.
                evicted.append(subscriber_id)
                self.unsubscribe(world_id, subscriber_id)

        self._last_sequence[world_id] = sequence
        return PublishResult(delivered, tuple(evicted))
