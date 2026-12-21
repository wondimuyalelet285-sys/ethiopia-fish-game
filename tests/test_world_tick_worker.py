"""Unit tests for worker shutdown, interval validation, and retry-safe ticks."""
import threading
import unittest
from unittest.mock import Mock, patch

import world_tick_worker

from world_tick_worker import acquire_world_lock, run_worker


class WorldTickWorkerTests(unittest.TestCase):
    def test_database_connection_requires_dedicated_worker_url(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "WORLD_DATABASE_URL"):
                world_tick_worker.database_connection()

    def test_database_connection_uses_world_runtime_role(self):
        conn = Mock()
        with patch.dict("os.environ", {"WORLD_DATABASE_URL": "postgresql://worker-login/test"}, clear=True):
            with patch("world_tick_worker.psycopg.connect", return_value=conn) as connect:
                result = world_tick_worker.database_connection()
        self.assertIs(result, conn)
        connect.assert_called_once_with("postgresql://worker-login/test", connect_timeout=10)
        conn.execute.assert_called_once_with("SET ROLE fish_world_tick_runtime")

    def test_advisory_lock_success(self):
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = (True,)
        self.assertTrue(acquire_world_lock(conn))
        self.assertTrue(conn.autocommit)

    def test_advisory_lock_rejects_second_worker(self):
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = (False,)
        self.assertFalse(acquire_world_lock(conn))

    def test_ticks_and_stops_when_signalled(self):
        stop = threading.Event()
        service = Mock()

        def tick():
            stop.set()
            return {
                "world_id": "ethiopia-public-ocean",
                "sequence": 1,
                "fish": [{"fish_id": "fish-1"}],
                "spawned": 1,
            }

        service.tick.side_effect = tick
        run_worker(service, stop, interval_seconds=0.1)
        service.tick.assert_called_once_with()

    def test_rejects_unreasonable_tick_interval(self):
        with self.assertRaises(ValueError):
            run_worker(Mock(), threading.Event(), interval_seconds=0.01)


if __name__ == "__main__":
    unittest.main()
