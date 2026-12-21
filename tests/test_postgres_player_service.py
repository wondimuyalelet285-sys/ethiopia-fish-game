"""Integration tests for PostgreSQL player registration (migrations 001-005)."""
from __future__ import annotations

import os
import unittest
import uuid

import psycopg

from postgres_player_service import PostgresPlayerService


DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


@unittest.skipUnless(DATABASE_URL, "TEST_DATABASE_URL is required")
class PostgresPlayerServiceTests(unittest.TestCase):
    def setUp(self):
        self.user_id = 7_000_000_000 + uuid.uuid4().int % 1_000_000_000
        self.admin_connect = lambda: psycopg.connect(DATABASE_URL)

        def player_connect():
            conn = psycopg.connect(DATABASE_URL)
            conn.execute("SET ROLE fish_player_runtime")
            return conn

        self.service = PostgresPlayerService(player_connect)

    def tearDown(self):
        with self.admin_connect() as conn:
            conn.execute("DELETE FROM coin_accounts WHERE user_id=%s", (self.user_id,))
            conn.execute("DELETE FROM players WHERE user_id=%s", (self.user_id,))

    def test_register_creates_player_and_default_wallet(self):
        player = self.service.register_or_get(self.user_id, "telegram_user")
        self.assertEqual(player, {
            "user_id": self.user_id,
            "username": "telegram_user",
            "banned": False,
            "coins": 500,
        })

    def test_register_again_updates_username_without_resetting_balance(self):
        first = self.service.register_or_get(self.user_id, "old_name")
        self.assertEqual(first["coins"], 500)
        with self.admin_connect() as conn:
            conn.execute(
                "UPDATE coin_accounts SET balance=321 WHERE user_id=%s",
                (self.user_id,),
            )
        second = self.service.register_or_get(self.user_id, "new_name")
        self.assertEqual(second["username"], "new_name")
        self.assertEqual(second["coins"], 321)

    def test_invalid_user_id_is_rejected(self):
        with self.assertRaises(ValueError):
            self.service.register_or_get(0, "bad")


if __name__ == "__main__":
    unittest.main()
