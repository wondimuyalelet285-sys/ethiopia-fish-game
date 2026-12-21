"""PostgreSQL-backed player registration and wallet lookup.

The supplied connection factory must connect with a dedicated application login
that is a member of fish_player_runtime, then SET ROLE fish_player_runtime
before returning the connection. Never pass a database owner/superuser here.
"""
from __future__ import annotations

from typing import Any, Callable


class PostgresPlayerService:
    def __init__(self, connect: Callable[[], Any]):
        self.connect = connect

    def register_or_get(self, user_id: int, username: str = "") -> dict[str, Any]:
        if type(user_id) is not int or not 1 <= user_id <= 9_223_372_036_854_775_807:
            raise ValueError("user_id must be a positive PostgreSQL BIGINT")
        if not isinstance(username, str):
            raise ValueError("username must be a string")
        username = username[:64]

        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO players(user_id, username)
                    VALUES (%s, %s)
                    ON CONFLICT (user_id) DO UPDATE
                    SET username = EXCLUDED.username, updated_at = NOW()
                    RETURNING user_id, username, banned
                    """,
                    (user_id, username),
                )
                player = cur.fetchone()
                cur.execute(
                    """
                    INSERT INTO coin_accounts(user_id)
                    VALUES (%s)
                    ON CONFLICT (user_id) DO NOTHING
                    """,
                    (user_id,),
                )
                cur.execute(
                    """
                    SELECT p.user_id, p.username, p.banned, a.balance
                    FROM players AS p
                    JOIN coin_accounts AS a ON a.user_id = p.user_id
                    WHERE p.user_id = %s
                    """,
                    (user_id,),
                )
                row = cur.fetchone()
                if row is None:
                    raise RuntimeError("Player wallet was not created")
                return {
                    "user_id": int(row[0]),
                    "username": row[1],
                    "banned": bool(row[2]),
                    "coins": int(row[3]),
                }
