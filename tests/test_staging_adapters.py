import unittest
from contextlib import contextmanager

from staging_adapters import (
    PostgresStagingRepository,
    StagingAdapterConfigurationError,
    _validate_postgres_url,
    _validate_redis_url,
)


class FakeCursor:
    def __init__(self, rows):
        self.rows = list(rows)
        self.executed = []

    def execute(self, query, params=None):
        self.executed.append((query, params))

    def fetchone(self):
        return self.rows.pop(0)

    def fetchall(self):
        return self.rows.pop(0)


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor

    @contextmanager
    def cursor(self):
        yield self._cursor


class FakePool:
    def __init__(self, cursor):
        self._connection = FakeConnection(cursor)

    @contextmanager
    def connection(self):
        yield self._connection


class StagingAdapterTests(unittest.TestCase):
    def test_postgres_requires_tls(self):
        for url in (
            "postgresql://user:pass@db.example.test/game",
            "postgresql://user:pass@db.example.test/game?sslmode=disable",
            "postgresql://user:pass@db.example.test/game?sslmode=require&sslmode=verify-full",
            "postgresql://user:pass@ethiopia-fish-game.onrender.com/game?sslmode=require",
            "postgresql://user:pass@ethiopia-fish-game.onrender.com./game?sslmode=require",
        ):
            with self.subTest(url=url), self.assertRaises(StagingAdapterConfigurationError):
                _validate_postgres_url(url)

    def test_postgres_accepts_tls_modes(self):
        for mode in ("require", "verify-ca", "verify-full"):
            _validate_postgres_url(f"postgresql://user:pass@db.example.test/game?sslmode={mode}")

    def test_redis_requires_tls_and_dedicated_acl_identity(self):
        for url in (
            "redis://cache.example.test:6379/0",
            "rediss:///0",
            "rediss://ethiopia-fish-game.onrender.com:6379/0",
            "rediss://ethiopia-fish-game.onrender.com.:6379/0",
            "rediss://:secret@cache.example.test:6379/0",
            "rediss://default:secret@cache.example.test:6379/0",
            "rediss://web@cache.example.test:6379/0",
        ):
            with self.subTest(url=url), self.assertRaises(StagingAdapterConfigurationError):
                _validate_redis_url(url)

    def test_redis_accepts_tls_and_named_acl_identity(self):
        _validate_redis_url("rediss://web_user:secret@cache.example.test:6379/0")

    def test_ban_lookup_fails_closed_for_missing_player(self):
        cursor = FakeCursor([None])
        repository = PostgresStagingRepository(FakePool(cursor))
        self.assertTrue(repository.player_is_banned(123))
        self.assertTrue(repository.player_is_banned(0))
        self.assertIn("SELECT banned FROM players", cursor.executed[0][0])

    def test_ban_lookup_returns_database_value(self):
        repository = PostgresStagingRepository(FakePool(FakeCursor([(False,)])))
        self.assertFalse(repository.player_is_banned(123))

    def test_snapshot_maps_authoritative_rows(self):
        cursor = FakeCursor([
            (42,),
            [("fish-1", "golden_fish", 0.2, 0.3, 0.01, -0.02, 0.04, 80)],
        ])
        repository = PostgresStagingRepository(FakePool(cursor))
        self.assertEqual(repository.load_snapshot(), {
            "world_id": "ethiopia-public-ocean",
            "sequence": 42,
            "fish": [{
                "fish_id": "fish-1", "kind": "golden_fish", "x": 0.2, "y": 0.3,
                "vx": 0.01, "vy": -0.02, "radius": 0.04, "reward": 80,
            }],
        })
        self.assertIn(
            "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY",
            cursor.executed[0][0],
        )

    def test_snapshot_rejects_uninitialized_world(self):
        repository = PostgresStagingRepository(FakePool(FakeCursor([None])))
        with self.assertRaisesRegex(LookupError, "not initialized"):
            repository.load_snapshot()


if __name__ == "__main__":
    unittest.main()
