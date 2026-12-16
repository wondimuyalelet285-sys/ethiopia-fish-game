"""PostgreSQL integration tests for shared-world movement and snapshots."""
import os
import unittest
import uuid

import psycopg

from postgres_world_service import PostgresWorldService, WorldTickRejected


DATABASE_URL = os.getenv("TEST_DATABASE_URL")


@unittest.skipUnless(DATABASE_URL, "TEST_DATABASE_URL is not configured")
class PostgresWorldServiceTests(unittest.TestCase):
    def setUp(self):
        self.world = "world-test-" + str(uuid.uuid4())
        self.fish_ids = []
        self.connect = lambda: psycopg.connect(DATABASE_URL)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("INSERT INTO game_worlds(world_id) VALUES (%s)", (self.world,))
        self.service = PostgresWorldService(self.connect, self.world)

    def tearDown(self):
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM world_event_outbox WHERE world_id=%s", (self.world,))
            cur.execute("DELETE FROM world_fish WHERE world_id=%s", (self.world,))
            cur.execute("DELETE FROM game_worlds WHERE world_id=%s", (self.world,))

    def add_fish(self, x, y, vx, vy):
        fish_id = uuid.uuid4()
        self.fish_ids.append(fish_id)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """INSERT INTO world_fish(world_id,fish_id,x,y,vx,vy,radius,reward)
                   VALUES (%s,%s,%s,%s,%s,%s,0.05,3)""",
                (self.world, fish_id, x, y, vx, vy),
            )
        return fish_id

    def test_tick_moves_all_fish_and_wraps_at_edges(self):
        self.add_fish(0.9, 0.1, 0.2, -0.2)
        self.add_fish(0.2, 0.8, -0.1, 0.1)
        result = self.service.tick(1.0)
        self.assertEqual(result["moved_fish"], 2)
        self.assertEqual(result["sequence"], 1)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT event_type, payload FROM world_event_outbox WHERE world_id=%s",
                (self.world,),
            )
            event_type, payload = cur.fetchone()
            self.assertEqual(event_type, "fish_moved")
            self.assertEqual(payload["dt"], 1.0)
            self.assertEqual(payload["moved_fish"], 2)
        state = self.service.snapshot()
        self.assertEqual(len(state["fish"]), 2)
        for fish in state["fish"]:
            self.assertAlmostEqual(fish["x"], 0.1, places=6)
            self.assertAlmostEqual(fish["y"], 0.9, places=6)

    def test_empty_world_tick_advances_sequence(self):
        result = self.service.tick(0.1)
        self.assertEqual(result["moved_fish"], 0)
        self.assertEqual(result["spawned_fish"], 2)
        self.assertEqual(result["removed_fish"], 0)
        self.assertEqual(result["sequence"], 2)
        state = self.service.snapshot()
        self.assertEqual(len(state["fish"]), 2)
        self.assertTrue(all(f["kind"] in {"fish", "golden_fish", "shark", "scorpion", "bomb"} for f in state["fish"]))
        for fish in state["fish"]:
            if fish["kind"] in {"shark", "scorpion", "bomb"}:
                self.assertEqual(fish["reward"], 0)
            elif fish["kind"] == "golden_fish":
                self.assertEqual(fish["reward"], 80)

    def test_world_population_is_capped_and_spawn_rate_is_bounded(self):
        first = self.service.tick(0.1)
        second = self.service.tick(0.1)
        self.assertEqual(first["spawned_fish"], 2)
        self.assertEqual(second["spawned_fish"], 0)
        state = self.service.snapshot()
        self.assertEqual(len(state["fish"]), 2)

    def test_snapshot_is_sorted_and_includes_shared_sequence(self):
        second = self.add_fish(0.3, 0.4, 0.0, 0.0)
        first = self.add_fish(0.6, 0.7, 0.0, 0.0)
        state = self.service.snapshot()
        self.assertEqual(state["sequence"], 0)
        self.assertEqual([f["fish_id"] for f in state["fish"]], sorted([str(first), str(second)]))
        self.assertTrue(all(f["kind"] == "fish" for f in state["fish"]))

    def test_invalid_tick_duration_rejected_before_database_access(self):
        service = PostgresWorldService(lambda: self.fail("database must not be opened"), self.world)
        for value in (0, -0.1, 1.01, True, float("nan"), float("inf")):
            with self.subTest(value=value):
                with self.assertRaises(WorldTickRejected):
                    service.tick(value)


if __name__ == "__main__":
    unittest.main()
