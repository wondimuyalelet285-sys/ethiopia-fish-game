"""Real PostgreSQL integration coverage for the SQLite staging importer.

Runs only against the disposable CI database after its migrations are applied.
"""
from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

import psycopg

from scripts.import_sqlite_to_postgres import import_sqlite_to_postgres


DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "")


@unittest.skipUnless(DATABASE_URL, "TEST_DATABASE_URL is required for PostgreSQL integration")
class SQLitePostgresImportIntegrationTests(unittest.TestCase):
    def setUp(self):
        # This test is intentionally restricted to the disposable CI database.
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute("TRUNCATE coin_ledger, coin_accounts, players RESTART IDENTITY CASCADE")

    def tearDown(self):
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute("TRUNCATE coin_ledger, coin_accounts, players RESTART IDENTITY CASCADE")

    def test_imports_exact_balances_and_refuses_a_second_import(self):
        with tempfile.TemporaryDirectory() as directory:
            source_path = Path(directory) / "legacy-copy.db"
            with sqlite3.connect(source_path) as source:
                source.execute(
                    """CREATE TABLE players (
                        user_id INTEGER PRIMARY KEY,
                        username TEXT DEFAULT '',
                        coins INTEGER NOT NULL DEFAULT 500,
                        banned INTEGER NOT NULL DEFAULT 0,
                        created_at INTEGER NOT NULL
                    )"""
                )
                source.executemany(
                    "INSERT INTO players(user_id, username, coins, banned, created_at) VALUES(?,?,?,?,?)",
                    [
                        (900001, "alpha", 500, 0, 1700000000),
                        (900002, "beta", 0, 1, 1700000001),
                        (900003, "gamma", 80, 0, 1700000002),
                    ],
                )

            report = import_sqlite_to_postgres(source_path, DATABASE_URL)
            self.assertEqual(report["ok"], True)
            self.assertEqual(report["players_imported"], 3)
            self.assertEqual(report["positive_balance_opening_entries"], 2)

            with psycopg.connect(DATABASE_URL) as conn:
                players = conn.execute(
                    "SELECT user_id, username, banned FROM players ORDER BY user_id"
                ).fetchall()
                accounts = conn.execute(
                    "SELECT user_id, balance FROM coin_accounts ORDER BY user_id"
                ).fetchall()
                ledger = conn.execute(
                    "SELECT user_id, delta, balance_after, reason "
                    "FROM coin_ledger ORDER BY user_id"
                ).fetchall()

            self.assertEqual(
                players,
                [(900001, "alpha", False), (900002, "beta", True), (900003, "gamma", False)],
            )
            self.assertEqual(accounts, [(900001, 500), (900002, 0), (900003, 80)])
            self.assertEqual(
                ledger,
                [
                    (900001, 500, 500, "admin_adjustment"),
                    (900003, 80, 80, "admin_adjustment"),
                ],
            )

            with self.assertRaisesRegex(RuntimeError, "must have empty"):
                import_sqlite_to_postgres(source_path, DATABASE_URL)

            with psycopg.connect(DATABASE_URL) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM players").fetchone()[0], 3)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM coin_ledger").fetchone()[0], 2)


if __name__ == "__main__":
    unittest.main()
