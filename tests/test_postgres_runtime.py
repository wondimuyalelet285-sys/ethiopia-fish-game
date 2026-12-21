"""Unit tests for PostgreSQL runtime connection role selection."""
from unittest import TestCase
from unittest.mock import Mock, patch

from postgres_runtime import postgres_connection_factory


class PostgresRuntimeTests(TestCase):
    def test_rejects_unapproved_role(self):
        with self.assertRaises(ValueError):
            postgres_connection_factory("postgresql://unused", "postgres")

    def test_requires_database_url(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(RuntimeError):
                postgres_connection_factory(None, "fish_web_runtime")

    @patch("postgres_runtime.psycopg.connect")
    def test_sets_exact_runtime_role_before_returning_connection(self, connect):
        conn = Mock()
        connect.return_value = conn
        factory = postgres_connection_factory(
            "postgresql://app:secret@localhost/fish", "fish_shot_runtime"
        )
        self.assertIs(factory(), conn)
        conn.execute.assert_called_once_with("SET ROLE fish_shot_runtime")

    @patch("postgres_runtime.psycopg.connect")
    def test_closes_connection_if_role_setup_fails(self, connect):
        conn = Mock()
        conn.execute.side_effect = RuntimeError("role denied")
        connect.return_value = conn
        factory = postgres_connection_factory(
            "postgresql://app:secret@localhost/fish", "fish_player_runtime"
        )
        with self.assertRaises(RuntimeError):
            factory()
        conn.close.assert_called_once_with()
