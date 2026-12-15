"""PostgreSQL-backed shared-world movement and snapshot prototype.

This service is isolated from FastAPI/Render. Movement and world sequence
updates are committed atomically; snapshots use one repeatable-read view.
"""
from __future__ import annotations

import json
import math
import uuid
from typing import Any, Callable


class WorldTickRejected(ValueError):
    """Raised when a world tick duration is invalid."""


class PostgresWorldService:
    def __init__(self, connect: Callable[[], Any], world_id: str = "ethiopia-public-ocean"):
        if not isinstance(world_id, str) or not world_id:
            raise ValueError("world_id is required")
        self.connect = connect
        self.world_id = world_id

    def tick(self, dt: float) -> dict[str, int | str]:
        if type(dt) not in (int, float) or not math.isfinite(dt) or not 0 < dt <= 1:
            raise WorldTickRejected("dt must be a finite number greater than 0 and at most 1 second")

        # Move fish first, then advance the sequence. This follows the same
        # fish-row -> world-row lock order as the shot service, avoiding a
        # world-row-first lock inversion with concurrent shots.
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE world_fish
                    SET
                        x = (x + vx * %s) - FLOOR(x + vx * %s),
                        y = (y + vy * %s) - FLOOR(y + vy * %s)
                    WHERE world_id = %s
                    """,
                    (dt, dt, dt, dt, self.world_id),
                )
                moved = cur.rowcount
                cur.execute(
                    """
                    UPDATE game_worlds
                    SET sequence = sequence + 1, updated_at = NOW()
                    WHERE world_id = %s
                    RETURNING sequence
                    """,
                    (self.world_id,),
                )
                row = cur.fetchone()
                if row is None:
                    raise LookupError("shared world is not initialized")
                sequence = int(row[0])
                # Fish move deterministically from their persisted velocities;
                # clients can apply dt locally without a huge per-fish payload.
                cur.execute(
                    """
                    INSERT INTO world_event_outbox
                        (event_id, world_id, sequence, event_type, payload)
                    VALUES (%s, %s, %s, 'fish_moved', %s::jsonb)
                    """,
                    (
                        str(uuid.uuid4()),
                        self.world_id,
                        sequence,
                        json.dumps(
                            {"dt": float(dt), "moved_fish": int(moved)},
                            separators=(",", ":"),
                        ),
                    ),
                )
                return {
                    "world_id": self.world_id,
                    "sequence": sequence,
                    "moved_fish": moved,
                }

    def snapshot(self) -> dict[str, Any]:
        # Both reads see the same committed database snapshot even if a tick
        # or shot commits while this response is being assembled.
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                cur.execute(
                    "SELECT sequence FROM game_worlds WHERE world_id = %s",
                    (self.world_id,),
                )
                world = cur.fetchone()
                if world is None:
                    raise LookupError("shared world is not initialized")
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
