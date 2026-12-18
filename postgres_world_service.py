"""PostgreSQL-backed shared-world movement, spawning and snapshots.

This service is isolated from FastAPI/Render. All world mutations and their
ordered outbox events commit atomically in one transaction.
"""
from __future__ import annotations

import json
import math
import secrets
import uuid
from typing import Any, Callable


class WorldTickRejected(ValueError):
    """Raised when a world tick duration is invalid."""


# Server-owned arcade profile. These are staging defaults, not client inputs.
MAX_WORLD_ENTITIES = 24
MAX_SPAWNS_PER_TICK = 4
ENTITY_LIFETIME_SECONDS = 45
SPAWN_INTERVAL_SECONDS = 2
ENTITY_PROFILE = (
    ("fish", 67, 1, 1000, 0.035),
    ("golden_fish", 10, 80, 80, 0.045),
    ("shark", 4, 30, 80, 0.050),   # easy
    ("shark", 3, 100, 200, 0.060), # medium
    ("shark", 1, 250, 400, 0.075), # hard
    ("scorpion", 6, 120, 120, 0.040),
    ("strong_scorpion", 3, 0, 0, 0.055),
    ("bomb", 3, 780, 780, 0.035),
)


def _wave_positions(size: int, start: float, pattern: str = "line") -> list[float]:
    """Return bounded spawn lanes for a coordinated arcade wave."""
    if type(size) is not int or not 1 <= size <= MAX_SPAWNS_PER_TICK:
        raise ValueError("invalid_wave_size")
    if type(start) not in (int, float) or not math.isfinite(start) or not 0.08 <= start <= 0.92:
        raise ValueError("invalid_wave_start")
    if pattern not in ("line", "fan", "wide", "sweep"):
        raise ValueError("invalid_wave_pattern")
    if pattern == "fan":
        offsets = [(index - (size - 1) / 2) * 0.07 for index in range(size)]
    elif pattern == "wide":
        offsets = [(index - (size - 1) / 2) * 0.16 for index in range(size)]
    else:
        offsets = [index * 0.07 for index in range(size)]
    return [min(0.92, max(0.08, float(start) + offset)) for offset in offsets]


def _wave_drift(edge: int, index: int, size: int, pattern: str) -> float:
    """Return a small coordinated sideways drift for a sweeping wave."""
    if type(edge) is not int or not 0 <= edge <= 3:
        raise ValueError("invalid_spawn_edge")
    if type(size) is not int or not 1 <= size <= MAX_SPAWNS_PER_TICK:
        raise ValueError("invalid_wave_size")
    if type(index) is not int or not 0 <= index < size:
        raise ValueError("invalid_wave_index")
    if pattern not in ("line", "fan", "wide", "sweep"):
        raise ValueError("invalid_wave_pattern")
    if pattern != "sweep" or size == 1:
        return 0.0
    return (index - (size - 1) / 2) * 0.036


def _new_entity(spawn_edge: int | None = None, along_edge: float | None = None) -> dict[str, Any]:
    """Create bounded authoritative entity attributes; never accept client values."""
    roll = secrets.randbelow(100)
    cumulative = 0
    kind = "fish"
    reward_min, reward_max, radius = 1, 10, 0.035
    for candidate, weight, low, high, size in ENTITY_PROFILE:
        cumulative += weight
        if roll < cumulative:
            kind, reward_min, reward_max, radius = candidate, low, high, size
            break
    # Spawn from any edge so the shared ocean has traffic in every direction.
    edge = secrets.randbelow(4) if spawn_edge is None else spawn_edge  # 0=left, 1=right, 2=top, 3=bottom
    if type(edge) is not int or not 0 <= edge <= 3:
        raise ValueError("invalid_spawn_edge")
    speed_roll = secrets.randbelow(36)
    # Different entity classes have readable movement personalities:
    # sharks are fast, bombs drift slowly, and scorpions move at a steady pace.
    if kind == "shark":
        speed = 0.045 + speed_roll / 1000
    elif kind == "bomb":
        speed = 0.018 + speed_roll / 2000
    elif kind in ("scorpion", "strong_scorpion"):
        speed = 0.030 + speed_roll / 1000
    else:
        speed = 0.025 + speed_roll / 1000
    drift = (secrets.randbelow(81) - 40) / 1000
    along_edge = (0.08 + secrets.randbelow(8400) / 10000) if along_edge is None else along_edge
    if type(along_edge) not in (int, float) or not math.isfinite(along_edge) or not 0.08 <= along_edge <= 0.92:
        raise ValueError("invalid_spawn_position")
    if edge == 0:
        x, y, vx, vy = 0.0, along_edge, speed, drift
    elif edge == 1:
        x, y, vx, vy = 1.0, along_edge, -speed, drift
    elif edge == 2:
        x, y, vx, vy = along_edge, 0.0, drift, speed
    else:
        x, y, vx, vy = along_edge, 1.0, drift, -speed
    return {
        "fish_id": str(uuid.uuid4()),
        "entity_type": kind,
        "x": x,
        "y": y,
        "vx": vx,
        "vy": vy,
        "radius": radius,
        "reward": reward_min + secrets.randbelow(reward_max - reward_min + 1),
    }


class PostgresWorldService:
    def __init__(self, connect: Callable[[], Any], world_id: str = "ethiopia-public-ocean"):
        if not isinstance(world_id, str) or not world_id:
            raise ValueError("world_id is required")
        self.connect = connect
        self.world_id = world_id

    def tick(self, dt: float) -> dict[str, int | str]:
        if type(dt) not in (int, float) or not math.isfinite(dt) or not 0 < dt <= 1:
            raise WorldTickRejected("dt must be a finite number greater than 0 and at most 1 second")

        # Lock order is fish rows -> world row, matching shot resolution.
        # The tick is designed for exactly one authoritative worker process.
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE world_fish
                    SET
                        x = x + vx * %s,
                        y = y + vy * %s
                    WHERE world_id = %s
                    """,
                    (dt, dt, self.world_id),
                )
                moved = cur.rowcount
                cur.execute(
                    "SELECT COUNT(*), MAX(spawned_at) FROM world_fish WHERE world_id = %s",
                    (self.world_id,),
                )
                count, last_spawned = cur.fetchone()
                cur.execute(
                    """
                    DELETE FROM world_fish
                    WHERE world_id = %s
                      AND (
                          spawned_at < NOW() - (%s * INTERVAL '1 second')
                          OR x < -0.12 OR x > 1.12
                          OR y < -0.12 OR y > 1.12
                      )
                    RETURNING fish_id
                    """,
                    (self.world_id, ENTITY_LIFETIME_SECONDS),
                )
                removed_ids = [str(row[0]) for row in cur.fetchall()]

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

                def append_event(event_type: str, payload: dict[str, Any]) -> None:
                    nonlocal sequence
                    cur.execute(
                        """
                        INSERT INTO world_event_outbox
                            (event_id, world_id, sequence, event_type, payload)
                        VALUES (%s, %s, %s, %s, %s::jsonb)
                        """,
                        (str(uuid.uuid4()), self.world_id, sequence,
                         event_type, json.dumps(payload, separators=(",", ":"))),
                    )

                append_event("fish_moved", {"dt": float(dt), "moved_fish": int(moved)})

                if removed_ids:
                    sequence += 1
                    cur.execute(
                        "UPDATE game_worlds SET sequence = %s WHERE world_id = %s",
                        (sequence, self.world_id),
                    )
                    append_event("fish_removed", {"fish_ids": removed_ids})

                # Spawn up to four entities every two seconds, with a hard cap.
                # MAX(spawned_at) is captured before expiry deletion so a just-
                # emptied world cannot spawn on every rapid tick.
                spawn_due = last_spawned is None
                if last_spawned is not None:
                    cur.execute(
                        "SELECT %s <= NOW() - (%s * INTERVAL '1 second')",
                        (last_spawned, SPAWN_INTERVAL_SECONDS),
                    )
                    spawn_due = bool(cur.fetchone()[0])
                remaining = max(0, MAX_WORLD_ENTITIES - (int(count) - len(removed_ids)))
                spawned = []
                if spawn_due and remaining:
                    # A spawn tick is a coordinated wave: entities enter
                    # from the same edge with staggered spacing, like an arcade lane.
                    wave_size = min(MAX_SPAWNS_PER_TICK, remaining)
                    wave_edge = secrets.randbelow(4)
                    wave_start = 0.15 + secrets.randbelow(7000) / 10000
                    wave_pattern = ("line", "fan", "wide", "sweep")[secrets.randbelow(4)]
                    wave_positions = _wave_positions(wave_size, wave_start, wave_pattern)
                    for wave_index, wave_position in enumerate(wave_positions):
                        # Rotate members across the four entry edges so a wave
                        # fills the ocean from multiple directions, not one lane.
                        entity_edge = (wave_edge + wave_index) % 4
                        entity = _new_entity(entity_edge, wave_position)
                        lateral_drift = _wave_drift(entity_edge, wave_index, wave_size, wave_pattern)
                        if entity_edge in (0, 1):
                            entity["vy"] = lateral_drift
                        else:
                            entity["vx"] = lateral_drift
                        cur.execute(
                            """
                            INSERT INTO world_fish
                                (world_id, fish_id, entity_type, x, y, vx, vy, radius, reward)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            (self.world_id, entity["fish_id"], entity["entity_type"],
                             entity["x"], entity["y"], entity["vx"], entity["vy"],
                             entity["radius"], entity["reward"]),
                        )
                        spawned.append(entity)
                if spawned:
                    sequence += 1
                    cur.execute(
                        "UPDATE game_worlds SET sequence = %s WHERE world_id = %s",
                        (sequence, self.world_id),
                    )
                    append_event("fish_spawned", {"entities": spawned})

                return {
                    "world_id": self.world_id,
                    "sequence": sequence,
                    "moved_fish": moved,
                    "spawned_fish": len(spawned),
                    "removed_fish": len(removed_ids),
                }

    def snapshot(self) -> dict[str, Any]:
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
                    SELECT fish_id, entity_type, x, y, vx, vy, radius, reward
                    FROM world_fish
                    WHERE world_id = %s
                    ORDER BY fish_id
                    """,
                    (self.world_id,),
                )
                fish = [
                    {
                        "fish_id": str(row[0]), "kind": str(row[1]),
                        "x": float(row[2]), "y": float(row[3]),
                        "vx": float(row[4]), "vy": float(row[5]),
                        "radius": float(row[6]), "reward": int(row[7]),
                    }
                    for row in cur.fetchall()
                ]
                return {"world_id": self.world_id, "sequence": int(world[0]), "fish": fish}
