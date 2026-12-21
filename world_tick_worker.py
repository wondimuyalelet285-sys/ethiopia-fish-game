"""Single-process PostgreSQL shared-world tick worker for Render.

Run as a dedicated background worker, not inside the FastAPI web process.
WORLD_DATABASE_URL must belong to a dedicated login that is a member of
fish_world_tick_runtime; do not use a database owner or superuser credential.
"""
from __future__ import annotations

import logging
import os
import signal
import threading
import time
from typing import Any

import psycopg

from postgres_world_service import PostgresWorldService

logger = logging.getLogger("ethiopia_fish_world_worker")
WORLD_LOCK_KEY = 731942806


def acquire_world_lock(conn: Any) -> bool:
    """Prevent two worker instances from advancing the same world concurrently."""
    conn.autocommit = True
    row = conn.execute("SELECT pg_try_advisory_lock(%s)", (WORLD_LOCK_KEY,)).fetchone()
    return bool(row and row[0])


def database_connection() -> Any:
    database_url = os.getenv("WORLD_DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError("WORLD_DATABASE_URL is required for the world tick worker")
    conn = psycopg.connect(database_url, connect_timeout=10)
    try:
        conn.execute("SET ROLE fish_world_tick_runtime")
    except Exception:
        conn.close()
        raise
    return conn


def run_worker(
    service: PostgresWorldService,
    stop_event: threading.Event,
    interval_seconds: float = 0.75,
) -> None:
    if not 0.1 <= interval_seconds <= 10:
        raise ValueError("tick interval must be between 0.1 and 10 seconds")
    while not stop_event.is_set():
        started = time.monotonic()
        try:
            result = service.tick()
            logger.info(
                "world tick complete world_id=%s sequence=%s fish=%s spawned=%s",
                result["world_id"], result["sequence"],
                len(result["fish"]), result["spawned"],
            )
        except Exception:
            logger.exception("world tick failed; will retry on the next interval")
        remaining = max(0.0, interval_seconds - (time.monotonic() - started))
        stop_event.wait(remaining)


def main() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    stop_event = threading.Event()

    def request_shutdown(signum: int, _frame: Any) -> None:
        logger.info("received signal %s; stopping after current tick", signum)
        stop_event.set()

    signal.signal(signal.SIGTERM, request_shutdown)
    signal.signal(signal.SIGINT, request_shutdown)

    interval = float(os.getenv("WORLD_TICK_INTERVAL_SECONDS", "0.75"))
    service = PostgresWorldService(
        connect=database_connection,
        max_fish=int(os.getenv("WORLD_MAX_FISH", "36")),
        spawn_per_tick=int(os.getenv("WORLD_SPAWN_PER_TICK", "3")),
        ttl_seconds=int(os.getenv("WORLD_FISH_TTL_SECONDS", "90")),
    )
    # Keep this session open for the lifetime of the worker. PostgreSQL releases
    # the session advisory lock automatically if the process or connection dies.
    lock_conn = database_connection()
    try:
        if not acquire_world_lock(lock_conn):
            raise RuntimeError("another shared-world tick worker already holds the world lock")
        logger.info("starting shared-world tick worker interval=%s", interval)
        run_worker(service, stop_event, interval)
        logger.info("shared-world tick worker stopped cleanly")
    finally:
        lock_conn.close()


if __name__ == "__main__":
    main()
