"""Async dispatcher for the PostgreSQL transactional world-event outbox.

Delivery is at-least-once: a process can publish to Redis and crash before
acknowledging the row. Consumers must deduplicate by (world_id, sequence).
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, Callable
from uuid import UUID

from realtime_protocol import encode_world_event


class OutboxDispatchError(RuntimeError):
    """Raised when the outbox publisher contract is invalid."""


class PostgresOutboxDispatcher:
    def __init__(
        self,
        connect: Callable[[], Any],
        publish: Callable[[bytes], Any],
        *,
        batch_size: int = 100,
        lease_seconds: int = 30,
        publish_timeout: float = 5.0,
    ):
        if type(batch_size) is not int or not 1 <= batch_size <= 1000:
            raise ValueError("batch_size must be between 1 and 1000")
        if type(lease_seconds) is not int or not 5 <= lease_seconds <= 600:
            raise ValueError("lease_seconds must be between 5 and 600")
        if (
            isinstance(publish_timeout, bool)
            or not isinstance(publish_timeout, (int, float))
            or not 0.1 <= publish_timeout < lease_seconds
        ):
            raise ValueError("publish_timeout must be at least 0.1 seconds and shorter than the lease")
        self.connect = connect
        self.publish = publish
        self.batch_size = batch_size
        self.lease_seconds = lease_seconds
        self.publish_timeout = float(publish_timeout)

    def _claim(self) -> list[dict[str, Any]]:
        # Claim only the earliest unpublished event in each world. An earlier
        # leased or backoff-delayed event still blocks later sequences, so
        # parallel workers cannot publish sequence N+1 before sequence N.
        # SKIP LOCKED lets workers claim different worlds concurrently.
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    WITH candidates AS (
                        SELECT pending.outbox_id
                        FROM world_event_outbox AS pending
                        WHERE pending.published_at IS NULL
                          AND pending.available_at <= NOW()
                          AND (pending.lease_until IS NULL OR pending.lease_until < NOW())
                          AND NOT EXISTS (
                              SELECT 1
                              FROM world_event_outbox AS earlier
                              WHERE earlier.world_id = pending.world_id
                                AND earlier.published_at IS NULL
                                AND earlier.sequence < pending.sequence
                          )
                        ORDER BY pending.outbox_id
                        LIMIT %s
                        FOR UPDATE OF pending SKIP LOCKED
                    )
                    UPDATE world_event_outbox AS outbox
                    SET lease_until = NOW() + (%s * INTERVAL '1 second'),
                        lease_token = gen_random_uuid(),
                        attempts = attempts + 1
                    FROM candidates
                    WHERE outbox.outbox_id = candidates.outbox_id
                    RETURNING outbox.outbox_id, outbox.event_id, outbox.world_id,
                              outbox.sequence, outbox.event_type, outbox.payload,
                              outbox.attempts, outbox.lease_token
                    """,
                    (self.batch_size, self.lease_seconds),
                )
                rows = cur.fetchall()
                return [
                    {
                        "outbox_id": int(row[0]),
                        "event_id": str(row[1]),
                        "world_id": row[2],
                        "sequence": int(row[3]),
                        "event_type": row[4],
                        "payload": row[5] if isinstance(row[5], dict) else json.loads(row[5]),
                        "attempts": int(row[6]),
                        # Keep psycopg's native UUID value so UUID comparisons
                        # bind with the PostgreSQL UUID type, not text.
                        "lease_token": row[7],
                    }
                    for row in rows
                ]

    def _renew(self, outbox_id: int, lease_token: UUID) -> bool:
        """Renew a claimed row immediately before publishing it.

        Rows may wait in a claimed batch while earlier worlds are published.
        Renewing at dispatch time prevents queue wait from consuming the lease.
        """
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE world_event_outbox
                    SET lease_until = NOW() + (%s * INTERVAL '1 second')
                    WHERE outbox_id = %s AND lease_token = %s
                      AND published_at IS NULL
                    RETURNING outbox_id
                    """,
                    (self.lease_seconds, outbox_id, lease_token),
                )
                return cur.fetchone() is not None

    def _ack(self, outbox_id: int, lease_token: UUID) -> None:
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE world_event_outbox
                    SET published_at = NOW(), lease_until = NULL, lease_token = NULL, last_error = NULL
                    WHERE outbox_id = %s AND lease_token = %s AND published_at IS NULL
                    """,
                    (outbox_id, lease_token),
                )

    def _retry(self, outbox_id: int, lease_token: UUID, attempts: int, error: Exception) -> None:
        delay = min(300, 2 ** min(attempts, 8))
        # Store the exception class, not arbitrary exception text that might
        # contain credentials, hostnames, or connection details.
        error_name = type(error).__name__[:100]
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE world_event_outbox
                    SET lease_until = NULL, lease_token = NULL,
                        available_at = NOW() + (%s * INTERVAL '1 second'),
                        last_error = %s
                    WHERE outbox_id = %s AND lease_token = %s AND published_at IS NULL
                    """,
                    (delay, error_name, outbox_id, lease_token),
                )

    async def dispatch_once(self) -> dict[str, int]:
        """Claim a batch, publish events, and acknowledge or schedule retries."""
        rows = await asyncio.to_thread(self._claim)
        published = failed = 0
        for row in rows:
            try:
                # The row may have waited behind earlier batch items. Renew
                # only if this worker still owns the fencing token; never
                # publish after another worker has reclaimed the event.
                owns_lease = await asyncio.to_thread(
                    self._renew, row["outbox_id"], row["lease_token"]
                )
                if not owns_lease:
                    failed += 1
                    continue
                raw = encode_world_event(
                    row["world_id"],
                    row["sequence"],
                    row["event_type"],
                    row["payload"],
                )
                result = self.publish(raw)
                if hasattr(result, "__await__"):
                    # A stuck Redis publish must not pin this worker forever or
                    # outlive its database lease indefinitely.
                    await asyncio.wait_for(result, timeout=self.publish_timeout)
                else:
                    raise OutboxDispatchError("publish callback must be asynchronous")
                await asyncio.to_thread(self._ack, row["outbox_id"], row["lease_token"])
                published += 1
            except Exception as exc:
                await asyncio.to_thread(
                    self._retry, row["outbox_id"], row["lease_token"], row["attempts"], exc
                )
                failed += 1
        return {"claimed": len(rows), "published": published, "failed": failed}
