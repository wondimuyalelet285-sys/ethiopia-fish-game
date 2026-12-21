"""Authoritative shared-world fish movement and spawning service."""
from __future__ import annotations

import json
import random
import uuid
from typing import Any, Callable


class PostgresWorldService:
    def __init__(
        self,
        connect: Callable[[], Any],
        world_id: str = "ethiopia-public-ocean",
        max_fish: int = 36,
        spawn_per_tick: int = 3,
        ttl_seconds: int = 90,
        rng: Any = None,
    ):
        if not world_id or max_fish < 1 or spawn_per_tick < 0 or ttl_seconds < 1:
            raise ValueError("invalid world service configuration")
        self.connect = connect
        self.world_id = world_id
        self.max_fish = max_fish
        self.spawn_per_tick = spawn_per_tick
        self.ttl_seconds = ttl_seconds
        self.rng = rng or random.SystemRandom()

    def tick(self) -> dict[str, Any]:
        """Move existing fish and spawn new fish from any of the four edges."""
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT sequence FROM game_worlds WHERE world_id=%s AND is_active=TRUE FOR UPDATE",
                    (self.world_id,),
                )
                world = cur.fetchone()
                if world is None:
                    raise RuntimeError("shared game world is missing or inactive")

                cur.execute(
                    """
                    UPDATE world_fish
                    SET x=GREATEST(0, LEAST(1, x+velocity_x)), y=GREATEST(0, LEAST(1, y+velocity_y))
                    WHERE world_id=%s
                      AND (expires_at IS NULL OR expires_at > NOW())
                    """,
                    (self.world_id,),
                )
                cur.execute(
                    """
                    DELETE FROM world_fish
                    WHERE world_id=%s
                      AND (expires_at <= NOW()
                           OR (x <= 0 AND velocity_x < 0)
                           OR (x >= 1 AND velocity_x > 0)
                           OR (y <= 0 AND velocity_y < 0)
                           OR (y >= 1 AND velocity_y > 0))
                    """,
                    (self.world_id,),
                )
                cur.execute(
                    "SELECT COUNT(*) FROM world_fish WHERE world_id=%s",
                    (self.world_id,),
                )
                current_count = int(cur.fetchone()[0])
                capacity = max(0, self.max_fish - current_count)
                spawn_count = min(capacity, self.spawn_per_tick)
                cur.execute(
                    """
                    SELECT fish_type_id, reward, hit_radius
                    FROM fish_types
                    WHERE is_active=TRUE
                    ORDER BY fish_type_id
                    """
                )
                types = cur.fetchall()
                spawned = []
                if spawn_count and types:
                    for _ in range(spawn_count):
                        fish_type_id, reward, radius = self.rng.choice(types)
                        edge = self.rng.choice(("left", "right", "top", "bottom"))
                        speed = self.rng.uniform(0.002, 0.009)
                        if edge == "left":
                            x, y, vx, vy = 0.0, self.rng.random(), speed, self.rng.uniform(-0.003, 0.003)
                        elif edge == "right":
                            x, y, vx, vy = 1.0, self.rng.random(), -speed, self.rng.uniform(-0.003, 0.003)
                        elif edge == "top":
                            x, y, vx, vy = self.rng.random(), 0.0, self.rng.uniform(-0.003, 0.003), speed
                        else:
                            x, y, vx, vy = self.rng.random(), 1.0, self.rng.uniform(-0.003, 0.003), -speed
                        fish_id = str(uuid.uuid4())
                        cur.execute(
                            """
                            INSERT INTO world_fish
                                (fish_id, world_id, fish_type_id, x, y, radius,
                                 reward, velocity_x, velocity_y, expires_at)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s,
                                    NOW() + (%s * INTERVAL '1 second'))
                            """,
                            (fish_id, self.world_id, fish_type_id, x, y, radius,
                             reward, vx, vy, self.ttl_seconds),
                        )
                        spawned.append(fish_id)

                cur.execute(
                    """
                    UPDATE game_worlds
                    SET sequence=sequence+1, updated_at=NOW()
                    WHERE world_id=%s
                    RETURNING sequence
                    """,
                    (self.world_id,),
                )
                sequence = int(cur.fetchone()[0])
                cur.execute(
                    """
                    SELECT fish_id, fish_type_id, x, y, radius, reward,
                           velocity_x, velocity_y
                    FROM world_fish
                    WHERE world_id=%s
                    ORDER BY spawned_at, fish_id
                    """,
                    (self.world_id,),
                )
                fish_rows = cur.fetchall()
                fish = [
                    {
                        "fish_id": str(row[0]), "type": row[1],
                        "x": float(row[2]), "y": float(row[3]),
                        "radius": float(row[4]), "reward": int(row[5]),
                        "vx": float(row[6]), "vy": float(row[7]),
                    }
                    for row in fish_rows
                ]
                cur.execute(
                    """
                    INSERT INTO world_event_outbox(event_id, world_id, sequence, event_type, payload)
                    VALUES (%s, %s, %s, 'world_tick', %s::jsonb)
                    """,
                    (str(uuid.uuid4()), self.world_id, sequence,
                     json.dumps({"fish": fish}, separators=(",", ":"))),
                )
                return {"world_id": self.world_id, "sequence": sequence,
                        "spawned": len(spawned), "fish": fish}
