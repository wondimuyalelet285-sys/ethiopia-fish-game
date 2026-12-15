"""Long-running async runner for the PostgreSQL transactional outbox.

Run as a dedicated process, not inside web request handlers. The dispatcher
owns leases/retries; this worker only polls, backs off on infrastructure errors,
and supports cooperative shutdown.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

logger = logging.getLogger("ethiopia_fish_game.outbox_worker")


class PostgresOutboxWorker:
    def __init__(
        self,
        dispatcher: Any,
        *,
        poll_interval: float = 0.25,
        error_backoff: float = 2.0,
        max_error_backoff: float = 30.0,
    ) -> None:
        for name, value, minimum, maximum in (
            ("poll_interval", poll_interval, 0.05, 30.0),
            ("error_backoff", error_backoff, 0.1, 60.0),
            ("max_error_backoff", max_error_backoff, 0.1, 300.0),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{name} must be a number")
            if not minimum <= value <= maximum:
                raise ValueError(f"{name} is outside the allowed range")
        if error_backoff > max_error_backoff:
            raise ValueError("error_backoff cannot exceed max_error_backoff")
        if not callable(getattr(dispatcher, "dispatch_once", None)):
            raise ValueError("dispatcher must provide dispatch_once()")
        self.dispatcher = dispatcher
        self.poll_interval = float(poll_interval)
        self.error_backoff = float(error_backoff)
        self.max_error_backoff = float(max_error_backoff)

    async def _wait_or_stop(self, stop_event: asyncio.Event, delay: float) -> bool:
        """Return True when shutdown was requested, False on timeout."""
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=delay)
            return True
        except asyncio.TimeoutError:
            return False

    async def run(self, stop_event: asyncio.Event) -> None:
        """Poll until stop_event is set; safe to cancel during cooperative wait."""
        error_delay = self.error_backoff
        while not stop_event.is_set():
            try:
                result = await self.dispatcher.dispatch_once()
                if not isinstance(result, dict):
                    raise TypeError("dispatcher returned an invalid result")
                # A successful database/broker round resets infrastructure backoff.
                error_delay = self.error_backoff
                if result.get("claimed", 0) == 0:
                    if await self._wait_or_stop(stop_event, self.poll_interval):
                        break
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # Do not log exception text: it may contain credentials or URLs.
                logger.error("Outbox dispatch cycle failed: %s", type(exc).__name__)
                if await self._wait_or_stop(stop_event, error_delay):
                    break
                error_delay = min(self.max_error_backoff, error_delay * 2)
