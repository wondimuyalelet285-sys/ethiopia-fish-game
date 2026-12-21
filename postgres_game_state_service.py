"""Read-only PostgreSQL game-state service for the Telegram Web App."""
from __future__ import annotations

from typing import Any, Callable

DEFAULT_WORLD_ID = "ethiopia-public-ocean"


class PostgresGameStateService:
    """Read shared fish positions using the fish_web_runtime role only."""

    def __init__(
        self,
        connect: Callable[[], Any],
        world_id: str = DEFAULT_WORLD_ID,
    ):
        if not world_id:
            raise ValueError("world_id is required")
        self.connect = connect
        self.world_id = world_id

    def get_state(self, player: dict[str, Any]) -> dict[str, Any]:
        """Return a player's wallet snapshot plus the current shared fish field.

        The player argument must come from PostgresPlayerService, which reads
        the wallet using fish_player_runtime. This service never reads balances.
        """
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT sequence
                    FROM game_worlds
                    WHERE world_id=%s AND is_active=TRUE
                    """,
                    (self.world_id,),
                )
                world = cur.fetchone()
                if world is None:
                    raise RuntimeError("Active shared game world is unavailable")

                cur.execute(
                    """
                    SELECT f.fish_id, f.fish_type_id, t.display_name,
                           f.x, f.y, f.radius, f.reward,
                           f.velocity_x, f.velocity_y
                    FROM world_fish AS f
                    JOIN fish_types AS t ON t.fish_type_id=f.fish_type_id
                    WHERE f.world_id=%s
                      AND (f.expires_at IS NULL OR f.expires_at > NOW())
                      AND t.is_active=TRUE
                    ORDER BY f.spawned_at, f.fish_id
                    """,
                    (self.world_id,),
                )
                fish = [
                    {
                        "fish_id": str(row[0]),
                        "fish_type_id": row[1],
                        "display_name": row[2],
                        "x": float(row[3]),
                        "y": float(row[4]),
                        "radius": float(row[5]),
                        "reward": int(row[6]),
                        "velocity_x": float(row[7]),
                        "velocity_y": float(row[8]),
                    }
                    for row in cur.fetchall()
                ]

        return {
            "user_id": int(player["user_id"]),
            "coins": int(player["coins"]),
            "shot_cost": 1,
            "world_id": self.world_id,
            "sequence": int(world[0]),
            "fish": fish,
        }
