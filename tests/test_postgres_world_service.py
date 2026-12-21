"""Integration tests for shared-world fish movement and spawning."""
from __future__ import annotations

import os
import unittest
import uuid

import psycopg

from postgres_world_service import PostgresWorldService

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
WORLD_ID = "ethiopia-public-ocean"


@unittest.skipUnless(DATABASE_URL, "TEST_DATABASE_URL is required")
class PostgresWorldServiceTests(unittest.TestCase):
    def setUp(self):
        self.connect = lambda: psycopg.connect(DATABASE_URL)
        with self.connect() as conn:
            conn.execute("DELETE FROM world_fish WHERE world_id=%s", (WORLD_ID,))
        self.service = PostgresWorldService(self.connect, max_fish=5, spawn_per_tick=2)

    def tearDown(self):
        with self.connect() as conn:
            conn.execute("DELETE FROM world_fish WHERE world_id=%s", (WORLD_ID,))

    def test_tick_spawns_fish_with_inward_motion(self):
        result = self.service.tick()
        self.assertEqual(result["spawned"], 2)
        self.assertEqual(len(result["fish"]), 2)
        for fish in result["fish"]:
            self.assertTrue(0 <= fish["x"] <= 1)
            self.assertTrue(0 <= fish["y"] <= 1)
            self.assertGreater(abs(fish["vx"]) + abs(fish["vy"]), 0)
            self.assertIn(fish["type"], {"small_fish", "medium_fish", "large_fish", "golden_fish", "bomb"})

    def test_tick_moves_existing_fish_and_respects_capacity(self):
        fish_id = uuid.uuid4()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO world_fish
                    (fish_id, world_id, fish_type_id, x, y, radius, reward,
                     velocity_x, velocity_y)
                VALUES (%s, %s, 'small_fish', 0.5, 0.5, 0.035, 120, 0.01, -0.01)
                """,
                (fish_id, WORLD_ID),
            )
        result = self.service.tick()
        moved = next(f for f in result["fish"] if f["fish_id"] == str(fish_id))
        self.assertAlmostEqual(moved["x"], 0.51)
        self.assertAlmostEqual(moved["y"], 0.49)
        self.assertLessEqual(len(result["fish"]), 5)

    def test_tick_removes_fish_that_exits_world_bounds(self):
        fish_id = uuid.uuid4()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO world_fish
                    (fish_id, world_id, fish_type_id, x, y, radius, reward,
                     velocity_x, velocity_y)
                VALUES (%s, %s, 'small_fish', 0.999, 0.5, 0.035, 120, 0.01, 0)
                """,
                (fish_id, WORLD_ID),
            )
        result = self.service.tick()
        self.assertNotIn(str(fish_id), {f["fish_id"] for f in result["fish"]})


if __name__ == "__main__":
    unittest.main()
