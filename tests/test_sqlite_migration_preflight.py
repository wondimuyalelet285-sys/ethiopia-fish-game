import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts.validate_sqlite_migration_source import (
    POSTGRES_BIGINT_MAX,
    PreflightError,
    inspect_sqlite_database,
)


class SQLiteMigrationPreflightTests(unittest.TestCase):
    def make_database(self, path, rows=(), *, primary_key=True):
        user_id_definition = "user_id INTEGER PRIMARY KEY" if primary_key else "user_id INTEGER"
        with sqlite3.connect(path) as conn:
            conn.execute(f"""
                CREATE TABLE players (
                    {user_id_definition},
                    username TEXT DEFAULT '',
                    coins INTEGER NOT NULL DEFAULT 500,
                    banned INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL
                )
            """)
            conn.executemany(
                "INSERT INTO players(user_id, username, coins, banned, created_at) VALUES (?, ?, ?, ?, ?)",
                rows,
            )

    def test_reports_safe_aggregate_summary_without_player_details(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.db"
            self.make_database(path, [
                (10, "alpha", 500, 0, 1700000000),
                (11, "beta", 0, 1, 1700000001),
            ])
            self.assertEqual(inspect_sqlite_database(path), {
                "ok": True,
                "integrity_check": "ok",
                "player_count": 2,
                "distinct_player_ids": 2,
                "total_virtual_coins": 500,
                "min_virtual_coins": 0,
                "max_virtual_coins": 500,
                "banned_players": 1,
                "unbanned_players": 1,
                "migration_writes_performed": 0,
            })

    def test_rejects_invalid_player_rows(self):
        invalid_rows = [
            (0, "bad", 10, 0, 1700000000),
            (12, "bad", -1, 0, 1700000000),
            (13, "bad", 10, 2, 1700000000),
            (14, "bad", 10, 0, 0),
            (15, "x" * 65, 10, 0, 1700000000),
            ("9223372036854775808", "too-large-id", 10, 0, 1700000000),
            (16, "too-large-balance", float(POSTGRES_BIGINT_MAX + 1), 0, 1700000000),
            (17, "too-large-time", 10, 0, 9_223_372_036_854_775_807),
        ]
        for row in invalid_rows:
            with self.subTest(row=row[0]), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "source.db"
                self.make_database(
                    path,
                    [row],
                    primary_key=(row[0] != "9223372036854775808"),
                )
                with self.assertRaises(PreflightError):
                    inspect_sqlite_database(path)

    def test_rejects_duplicate_player_ids_even_without_a_primary_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "duplicate.db"
            with sqlite3.connect(path) as conn:
                conn.execute("""
                    CREATE TABLE players (
                        user_id INTEGER,
                        username TEXT,
                        coins INTEGER,
                        banned INTEGER,
                        created_at INTEGER
                    )
                """)
                conn.executemany(
                    "INSERT INTO players VALUES (?, ?, ?, ?, ?)",
                    [
                        (21, "first", 10, 0, 1700000000),
                        (21, "second", 20, 0, 1700000001),
                    ],
                )
            with self.assertRaisesRegex(PreflightError, "duplicate user_id"):
                inspect_sqlite_database(path)

    def test_rejects_missing_database_and_missing_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(PreflightError, "does not exist"):
                inspect_sqlite_database(Path(tmp) / "missing.db")
            path = Path(tmp) / "wrong.db"
            with sqlite3.connect(path) as conn:
                conn.execute("CREATE TABLE unrelated (id INTEGER)")
            with self.assertRaisesRegex(PreflightError, "players table"):
                inspect_sqlite_database(path)

    def test_database_is_opened_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.db"
            self.make_database(path, [(20, "player", 25, 0, 1700000000)])
            inspect_sqlite_database(path)
            with sqlite3.connect(path) as conn:
                self.assertEqual(
                    conn.execute("SELECT coins FROM players WHERE user_id=20").fetchone()[0],
                    25,
                )


if __name__ == "__main__":
    unittest.main()
