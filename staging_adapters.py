"""Explicit staging-only PostgreSQL and Redis adapter construction.

No environment variables are read and no connections are opened at import time.
Callers must pass staging-only URLs from a secret manager after preflight.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs, urlparse

from redis_world_broker import RedisWorldBroker


class StagingAdapterConfigurationError(ValueError):
    """Raised when staging infrastructure configuration is unsafe."""


def _validate_postgres_url(database_url: str) -> None:
    if not isinstance(database_url, str) or not database_url:
        raise StagingAdapterConfigurationError("staging PostgreSQL URL is required")
    try:
        parsed = urlparse(database_url)
        query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=False)
        ssl_modes = query.get("sslmode", [])
    except ValueError:
        raise StagingAdapterConfigurationError("invalid staging PostgreSQL URL") from None
    if parsed.scheme not in ("postgres", "postgresql") or not parsed.hostname:
        raise StagingAdapterConfigurationError("staging PostgreSQL URL must use postgres:// or postgresql://")
    if parsed.hostname.lower() == "ethiopia-fish-game.onrender.com":
        raise StagingAdapterConfigurationError("live Render hostname cannot be used as a database host")
    if len(ssl_modes) != 1 or ssl_modes[0] not in ("require", "verify-ca", "verify-full"):
        raise StagingAdapterConfigurationError("PostgreSQL TLS sslmode=require, verify-ca, or verify-full is required")


def _validate_redis_url(redis_url: str) -> None:
    if not isinstance(redis_url, str) or not redis_url:
        raise StagingAdapterConfigurationError("staging Redis URL is required")
    try:
        parsed = urlparse(redis_url)
    except ValueError:
        raise StagingAdapterConfigurationError("invalid staging Redis URL") from None
    if parsed.scheme != "rediss" or not parsed.hostname:
        raise StagingAdapterConfigurationError("staging Redis URL must use rediss:// with TLS")
    if parsed.hostname.lower() == "ethiopia-fish-game.onrender.com":
        raise StagingAdapterConfigurationError("live Render hostname cannot be used as Redis host")


class PostgresStagingRepository:
    """Small synchronous repository used via the gateway's worker threads."""

    def __init__(self, pool: Any, world_id: str = "ethiopia-public-ocean") -> None:
        if pool is None or not callable(getattr(pool, "connection", None)):
            raise ValueError("a bounded PostgreSQL connection pool is required")
        if not isinstance(world_id, str) or not world_id:
            raise ValueError("world_id is required")
        self.pool = pool
        self.world_id = world_id

    def player_is_banned(self, user_id: int) -> bool:
        if type(user_id) is not int or user_id <= 0:
            return True
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT banned FROM players WHERE user_id = %s", (user_id,))
                row = cur.fetchone()
                return True if row is None else bool(row[0])

    def load_snapshot(self) -> dict[str, Any]:
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                # Keep the sequence and fish rows on one committed database
                # snapshot even if a world tick commits between these reads.
                cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                cur.execute(
                    "SELECT sequence FROM game_worlds WHERE world_id = %s",
                    (self.world_id,),
                )
                world = cur.fetchone()
                if world is None:
                    raise LookupError("staging shared world is not initialized")
                cur.execute(
                    """
                    SELECT fish_id, x, y, vx, vy, radius, reward
                    FROM world_fish
                    WHERE world_id = %s
                    ORDER BY fish_id
                    """,
                    (self.world_id,),
                )
                fish = [
                    {
                        "fish_id": str(row[0]),
                        "x": float(row[1]),
                        "y": float(row[2]),
                        "vx": float(row[3]),
                        "vy": float(row[4]),
                        "radius": float(row[5]),
                        "reward": int(row[6]),
                    }
                    for row in cur.fetchall()
                ]
                return {
                    "world_id": self.world_id,
                    "sequence": int(world[0]),
                    "fish": fish,
                }


def create_staging_postgres_pool(
    database_url: str,
    *,
    min_size: int = 1,
    max_size: int = 10,
    timeout: float = 5.0,
) -> Any:
    """Create a bounded, unopened psycopg pool; caller owns open/close lifecycle."""
    _validate_postgres_url(database_url)
    if type(min_size) is not int or type(max_size) is not int or not 1 <= min_size <= max_size <= 50:
        raise ValueError("pool sizes must satisfy 1 <= min_size <= max_size <= 50")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0.1 <= timeout <= 30:
        raise ValueError("pool timeout must be between 0.1 and 30 seconds")
    try:
        from psycopg_pool import ConnectionPool
    except ImportError as exc:
        raise RuntimeError("install the pinned staging psycopg_pool dependency") from exc
    return ConnectionPool(
        conninfo=database_url,
        min_size=min_size,
        max_size=max_size,
        timeout=float(timeout),
        open=False,
        kwargs={
            "autocommit": False,
            # Bound slow/blocked statements and lock waits so shutdown can
            # drain in-flight staging work predictably.
            "options": (
                "-c statement_timeout=5000 "
                "-c lock_timeout=3000 "
                "-c idle_in_transaction_session_timeout=10000"
            ),
        },
    )


def create_staging_redis_broker(
    redis_url: str,
    *,
    max_connections: int = 20,
) -> RedisWorldBroker:
    """Create a TLS-only async Redis broker; caller owns client close lifecycle."""
    _validate_redis_url(redis_url)
    if type(max_connections) is not int or not 1 <= max_connections <= 500:
        raise ValueError("max_connections must be between 1 and 500")
    try:
        from redis.asyncio import Redis
    except ImportError as exc:
        raise RuntimeError("install the pinned staging redis dependency") from exc
    client = Redis.from_url(
        redis_url,
        decode_responses=False,
        max_connections=max_connections,
        health_check_interval=30,
        socket_connect_timeout=3,
        socket_timeout=5,
    )
    return RedisWorldBroker(client)
