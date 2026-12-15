"""Small, deterministic shared-world simulation core.

This module is an isolated prototype. It is not wired into FastAPI or production
persistence yet. The caller must authenticate players and persist balances/results.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import hypot, isfinite
from threading import RLock


@dataclass
class Fish:
    entity_id: str
    x: float
    y: float
    vx: float
    vy: float
    radius: float
    reward: int


@dataclass(frozen=True)
class ShotResult:
    player_id: int
    shot_id: str
    accepted: bool
    hit: bool
    entity_id: str | None
    debit: int
    reward: int
    balance: int
    world_sequence: int
    reason: str | None = None


class SharedWorld:
    """One logical world; all players operate on the same fish collection."""

    WORLD_ID = "ethiopia-public-ocean"

    def __init__(self) -> None:
        self._fish: dict[str, Fish] = {}
        self._balances: dict[int, int] = {}
        self._results: dict[tuple[int, str], ShotResult] = {}
        self._sequence = 0
        self._lock = RLock()

    @property
    def sequence(self) -> int:
        with self._lock:
            return self._sequence

    def set_balance(self, player_id: int, coins: int) -> None:
        if type(player_id) is not int or player_id <= 0:
            raise ValueError("player_id must be a positive integer")
        if type(coins) is not int or coins < 0:
            raise ValueError("coins must be a non-negative integer")
        with self._lock:
            self._balances[player_id] = coins

    def add_fish(self, fish: Fish) -> None:
        values = (fish.x, fish.y, fish.vx, fish.vy, fish.radius)
        if not isinstance(fish.entity_id, str) or not fish.entity_id or not all(isfinite(v) for v in values):
            raise ValueError("fish requires an ID and finite coordinates")
        if fish.radius <= 0 or type(fish.reward) is not int or fish.reward < 0:
            raise ValueError("fish radius and reward are invalid")
        # Store an owned copy: callers must not be able to mutate live world
        # state after insertion without going through the simulation lock.
        owned_fish = Fish(
            entity_id=fish.entity_id, x=fish.x, y=fish.y,
            vx=fish.vx, vy=fish.vy, radius=fish.radius, reward=fish.reward,
        )
        with self._lock:
            if owned_fish.entity_id in self._fish:
                raise ValueError("fish entity_id already exists")
            self._fish[owned_fish.entity_id] = owned_fish
            self._sequence += 1

    def tick(self, dt: float) -> int:
        if not isfinite(dt) or dt < 0 or dt > 1:
            raise ValueError("dt must be between 0 and 1 second")
        with self._lock:
            for fish in self._fish.values():
                fish.x += fish.vx * dt
                fish.y += fish.vy * dt
            self._sequence += 1
            return self._sequence

    def fire(self, player_id: int, shot_id: str, x: float, y: float, amount: int) -> ShotResult:
        if type(player_id) is not int or player_id <= 0:
            raise ValueError("player_id must be a positive integer")
        if not isinstance(shot_id, str) or not shot_id or len(shot_id) > 80:
            raise ValueError("shot_id must be 1-80 characters")
        if not isfinite(x) or not isfinite(y):
            raise ValueError("aim coordinates must be finite")
        if type(amount) is not int or not 1 <= amount <= 50:
            raise ValueError("shot amount must be between 1 and 50")

        key = (player_id, shot_id)
        with self._lock:
            previous = self._results.get(key)
            if previous is not None:
                return previous

            balance = self._balances.get(player_id, 0)
            if balance < amount:
                result = ShotResult(player_id, shot_id, False, False, None, 0, 0,
                                    balance, self._sequence, "insufficient_coins")
                self._results[key] = result
                return result

            # The server, not the client, chooses the nearest eligible fish.
            target = min(
                (f for f in self._fish.values()
                 if hypot(f.x - x, f.y - y) <= f.radius),
                key=lambda f: hypot(f.x - x, f.y - y),
                default=None,
            )
            reward = target.reward if target else 0
            new_balance = balance - amount + reward
            self._balances[player_id] = new_balance
            if target is not None:
                del self._fish[target.entity_id]
            self._sequence += 1
            result = ShotResult(
                player_id, shot_id, True, target is not None,
                target.entity_id if target else None, amount, reward,
                new_balance, self._sequence,
            )
            self._results[key] = result
            return result

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "world_id": self.WORLD_ID,
                "sequence": self._sequence,
                "fish": [
                    {"entity_id": f.entity_id, "x": f.x, "y": f.y,
                     "radius": f.radius}
                    for f in sorted(self._fish.values(), key=lambda item: item.entity_id)
                ],
            }
