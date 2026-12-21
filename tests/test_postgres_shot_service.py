"""Integration tests for the PostgreSQL shot transaction service.

Run against a disposable database after migrations 001-004.
"""
from __future__ import annotations

import os
import unittest
import uuid

import psycopg

from postgres_shot_service import PostgresShotService, ShotRejected


DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
WORLD_ID = "ethiopia-public-ocean"


@unittest.skipUnless(DATABASE_URL, "TEST_DATABASE_URL is required")
class PostgresShotServiceTests(unittest.TestCase):
    def setUp(self):
        self.user_id = 8_000_000_000 + uuid.uuid4().int % 1_000_000_000
        self.fish_ids = []
        self.connect = lambda: psycopg.connect(DATABASE_URL)
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO players(user_id, username) VALUES (%s, 'shot-test')",
                (self.user_id,),
            )
            conn.execute(
                "INSERT INTO coin_accounts(user_id, balance) VALUES (%s, 500)",
                (self.user_id,),
            )
        self.service = PostgresShotService(self.connect)

    def tearDown(self):
        with self.connect() as conn:
            if self.fish_ids:
                conn.execute(
                    "DELETE FROM world_fish WHERE fish_id = ANY(%s)",
                    (self.fish_ids,),
                )
            conn.execute("DELETE FROM coin_ledger WHERE user_id=%s", (self.user_id,))
            conn.execute("DELETE FROM shot_commands WHERE player_id=%s", (self.user_id,))
            conn.execute("DELETE FROM coin_accounts WHERE user_id=%s", (self.user_id,))
            conn.execute("DELETE FROM players WHERE user_id=%s", (self.user_id,))

    def add_fish(self, reward=120, fish_type_id='small_fish'):
        fish_id = uuid.uuid4()
        self.fish_ids.append(fish_id)
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO world_fish
                    (fish_id, world_id, fish_type_id, x, y, radius, reward)
                VALUES (%s, %s, %s, 0.5, 0.5, 0.08, %s)
                """,
                (fish_id, WORLD_ID, fish_type_id, reward),
            )
        return fish_id

    def test_hit_charges_and_awards_snapshotted_fish_reward(self):
        fish_id = self.add_fish(120)
        result = self.service.fire(self.user_id, str(uuid.uuid4()), 0.5, 0.5, 1)
        self.assertTrue(result["ok"])
        self.assertTrue(result["hit"])
        self.assertEqual(result["reward"], 120)
        self.assertEqual(result["coins"], 619)
        with self.connect() as conn:
            self.assertIsNone(
                conn.execute("SELECT fish_id FROM world_fish WHERE fish_id=%s", (fish_id,)).fetchone()
            )
            rows = conn.execute(
                "SELECT delta, reason FROM coin_ledger WHERE user_id=%s ORDER BY ledger_id",
                (self.user_id,),
            ).fetchall()
        self.assertEqual(rows, [(-1, "shot_cost"), (120, "fish_reward")])

    def test_bomb_hit_awards_780_coins(self):
        self.add_fish(780, "bomb")
        result = self.service.fire(self.user_id, str(uuid.uuid4()), 0.5, 0.5, 1)
        self.assertTrue(result["ok"])
        self.assertTrue(result["hit"])
        self.assertEqual(result["reward"], 780)
        self.assertEqual(result["coins"], 1279)

    def test_expired_fish_cannot_be_hit(self):
        fish_id = self.add_fish(120)
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE world_fish
                SET spawned_at=NOW() - INTERVAL '2 minutes',
                    expires_at=NOW() - INTERVAL '1 minute'
                WHERE fish_id=%s
                """,
                (fish_id,),
            )
        result = self.service.fire(self.user_id, str(uuid.uuid4()), 0.5, 0.5, 1)
        self.assertTrue(result["ok"])
        self.assertFalse(result["hit"])
        self.assertEqual(result["reward"], 0)
        self.assertEqual(result["coins"], 499)

    def test_miss_charges_shot_cost_only(self):
        result = self.service.fire(self.user_id, str(uuid.uuid4()), 0.1, 0.1, 2)
        self.assertTrue(result["ok"])
        self.assertFalse(result["hit"])
        self.assertEqual(result["coins"], 498)

    def test_replayed_command_returns_same_result_without_double_charge(self):
        command_id = str(uuid.uuid4())
        first = self.service.fire(self.user_id, command_id, 0.1, 0.1, 3)
        second = self.service.fire(self.user_id, command_id, 0.9, 0.9, 50)
        self.assertEqual(first, second)
        with self.connect() as conn:
            balance = conn.execute(
                "SELECT balance FROM coin_accounts WHERE user_id=%s", (self.user_id,)
            ).fetchone()[0]
            count = conn.execute(
                "SELECT COUNT(*) FROM coin_ledger WHERE user_id=%s", (self.user_id,)
            ).fetchone()[0]
        self.assertEqual(balance, 497)
        self.assertEqual(count, 1)

    def test_insufficient_balance_is_not_charged(self):
        with self.connect() as conn:
            conn.execute(
                "UPDATE coin_accounts SET balance=0 WHERE user_id=%s", (self.user_id,)
            )
        result = self.service.fire(self.user_id, str(uuid.uuid4()), 0.1, 0.1, 1)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "insufficient_virtual_coins")
        with self.connect() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM coin_ledger WHERE user_id=%s", (self.user_id,)
            ).fetchone()[0]
        self.assertEqual(count, 0)

    def test_banned_player_is_not_charged(self):
        with self.connect() as conn:
            conn.execute("UPDATE players SET banned=TRUE WHERE user_id=%s", (self.user_id,))
        result = self.service.fire(self.user_id, str(uuid.uuid4()), 0.1, 0.1, 1)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "player_banned")
        with self.connect() as conn:
            balance = conn.execute(
                "SELECT balance FROM coin_accounts WHERE user_id=%s", (self.user_id,)
            ).fetchone()[0]
        self.assertEqual(balance, 500)

    def test_invalid_shot_is_rejected(self):
        with self.assertRaises(ShotRejected):
            self.service.fire(self.user_id, str(uuid.uuid4()), 1.2, 0.5, 1)


    def test_two_players_cannot_claim_the_same_fish(self):
        from concurrent.futures import ThreadPoolExecutor

        fish_id = self.add_fish(120)
        second_user_id = self.user_id + 2_000_000_000
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO players(user_id, username) VALUES (%s, 'shot-race')",
                (second_user_id,),
            )
            conn.execute(
                "INSERT INTO coin_accounts(user_id, balance) VALUES (%s, 500)",
                (second_user_id,),
            )

        try:
            def fire(user_id):
                return self.service.fire(
                    user_id, str(uuid.uuid4()), 0.5, 0.5, 1
                )

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(fire, [self.user_id, second_user_id]))

            self.assertEqual(sum(1 for result in results if result["hit"]), 1)
            self.assertEqual(sum(result["reward"] for result in results), 120)
            with self.connect() as conn:
                balances = conn.execute(
                    "SELECT user_id, balance FROM coin_accounts "
                    "WHERE user_id = ANY(%s) ORDER BY user_id",
                    ([self.user_id, second_user_id],),
                ).fetchall()
                fish_left = conn.execute(
                    "SELECT COUNT(*) FROM world_fish WHERE fish_id=%s",
                    (fish_id,),
                ).fetchone()[0]
            self.assertEqual(sorted(row[1] for row in balances), [499, 619])
            self.assertEqual(fish_left, 0)
        finally:
            with self.connect() as conn:
                conn.execute(
                    "DELETE FROM coin_ledger WHERE user_id=%s",
                    (second_user_id,),
                )
                conn.execute(
                    "DELETE FROM shot_commands WHERE player_id=%s",
                    (second_user_id,),
                )
                conn.execute(
                    "DELETE FROM coin_accounts WHERE user_id=%s",
                    (second_user_id,),
                )
                conn.execute(
                    "DELETE FROM players WHERE user_id=%s",
                    (second_user_id,),
                )



if __name__ == "__main__":
    unittest.main()
