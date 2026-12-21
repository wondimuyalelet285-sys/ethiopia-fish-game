"""Dedicated PostgreSQL connections with explicit least-privilege runtime roles."""
from __future__ import annotations

import os
from typing import Callable

import psycopg

ALLOWED_RUNTIME_ROLES = frozenset({
    "fish_player_runtime",
    "fish_web_runtime",
    "fish_shot_runtime",
    "fish_world_tick_runtime",
    "fish_outbox_runtime",
})


def postgres_connection_factory(
    database_url: str | None = None,
    role: str = "fish_web_runtime",
) -> Callable[[], psycopg.Connection]:
    """Return a connection factory that immediately assumes one approved role.

    DATABASE_URL must use a dedicated login role that is a member only of the
    runtime roles it needs. Never use the database owner or a superuser.
    """
    if role not in ALLOWED_RUNTIME_ROLES:
        raise ValueError("Unsupported PostgreSQL runtime role")
    url = (database_url or os.getenv("DATABASE_URL", "")).strip()
    if not url:
        raise RuntimeError("DATABASE_URL is required for PostgreSQL mode")

    def connect() -> psycopg.Connection:
        conn = psycopg.connect(url)
        try:
            conn.execute(f"SET ROLE {role}")
            return conn
        except Exception:
            conn.close()
            raise

    return connect
