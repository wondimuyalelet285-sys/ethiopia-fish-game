"""Integration tests for the read-only PostgreSQL game-state service."""
from __future__ import annotations
import os
import unittest
import uuid
import psycopg
from postgres_game_state_service import PostgresGameStateService
from postgres_player_service import PostgresPlayerService

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

@unittest.skipUnless(DATABASE_URL, "TEST_DATABASE_URL is required")
class PostgresGameStateServiceTests(unittest.TestCase):
    def setUp(self):
        self.user_id = 7_500_000_000 + uuid.uuid4().int % 1_000_000_000
        self.fish_id = uuid.uuid4()
        self.admin_connect = lambda: psycopg.connect(DATABASE_URL)
        def player_connect():
            conn = psycopg.connect(DATABASE_URL)
            conn.execute("SET ROLE fish_player_runtime")
            return conn
        def web_connect():
            conn = psycopg.connect(DATABASE_URL)
            conn.execute("SET ROLE fish_web_runtime")
            return conn
        self.player_service = PostgresPlayerService(player_connect)
        self.service = PostgresGameStateService(web_connect)
        self.player = self.player_service.register_or_get(self.user_id, "state_test")
        with self.admin_connect() as conn:
            conn.execute(
                """INSERT INTO world_fish
                   (fish_id, world_id, fish_type_id, x, y, radius, reward, velocity_x, velocity_y)
                   VALUES (%s, 'ethiopia-public-ocean', 'small_fish',
                           0.25, 0.75, 0.035, 120, -0.004, 0.002)""",
                (self.fish_id,),
            )

    def tearDown(self):
        with self.admin_connect() as conn:
            conn.execute("DELETE FROM world_fish WHERE fish_id=%s", (self.fish_id,))
            conn.execute("DELETE FROM coin_accounts WHERE user_id=%s", (self.user_id,))
            conn.execute("DELETE FROM players WHERE user_id=%s", (self.user_id,))

    def test_returns_wallet_snapshot_and_live_shared_fish(self):
        state = self.service.get_state(self.player)
        self.assertEqual(state["user_id"], self.user_id)
        self.assertEqual(state["coins"], 500)
        self.assertEqual(state["world_id"], "ethiopia-public-ocean")
        self.assertIn("sequence", state)
        fish = next(item for item in state["fish"] if item["fish_id"] == str(self.fish_id))
        self.assertEqual(fish["fish_type_id"], "small_fish")
        self.assertEqual(fish["reward"], 120)
        self.assertAlmostEqual(fish["velocity_x"], -0.004)

    def test_rejects_empty_world_id(self):
        with self.assertRaises(ValueError):
            PostgresGameStateService(lambda: None, world_id="")

if __name__ == "__main__":
    unittest.main()
