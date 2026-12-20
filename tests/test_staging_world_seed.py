import importlib.util
import os
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "seed_staging_world.py"
SPEC = importlib.util.spec_from_file_location("seed_staging_world", SCRIPT)
seed = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(seed)


class StagingWorldSeedTests(unittest.TestCase):
    def test_requires_explicit_staging_environment(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(SystemExit, "FISH_GAME_ENV=staging"):
                seed.validated_dsn()

    def test_requires_dedicated_staging_database_url(self):
        with patch.dict(os.environ, {"FISH_GAME_ENV": "staging"}, clear=True):
            with self.assertRaisesRegex(SystemExit, "FISH_STAGING_DATABASE_URL is required"):
                seed.validated_dsn()

    def test_rejects_wrong_database_name(self):
        dsn = "postgresql://user:pass@dpg-example.render.com:5432/not_staging?sslmode=require"
        with patch.dict(os.environ, {"FISH_GAME_ENV": "staging", "FISH_STAGING_DATABASE_URL": dsn}, clear=True):
            with self.assertRaisesRegex(SystemExit, "database name must be exactly"):
                seed.validated_dsn()

    def test_rejects_non_render_database_host(self):
        dsn = "postgresql://user:pass@localhost:5432/ethiopia_fish_game_staging_db?sslmode=require"
        with patch.dict(os.environ, {"FISH_GAME_ENV": "staging", "FISH_STAGING_DATABASE_URL": dsn}, clear=True):
            with self.assertRaisesRegex(SystemExit, "external hostname"):
                seed.validated_dsn()

    def test_requires_tls(self):
        dsn = "postgresql://user:pass@dpg-example.render.com:5432/ethiopia_fish_game_staging_db?sslmode=disable"
        with patch.dict(os.environ, {"FISH_GAME_ENV": "staging", "FISH_STAGING_DATABASE_URL": dsn}, clear=True):
            with self.assertRaisesRegex(SystemExit, "sslmode must require TLS"):
                seed.validated_dsn()

    def test_accepts_dedicated_render_staging_database_with_tls(self):
        dsn = "postgresql://user:pass@dpg-example.render.com:5432/ethiopia_fish_game_staging_db?sslmode=require"
        with patch.dict(os.environ, {"FISH_GAME_ENV": "staging", "FISH_STAGING_DATABASE_URL": dsn}, clear=True):
            self.assertEqual(seed.validated_dsn(), (dsn, "dpg-example.render.com"))

    def test_apply_is_explicit(self):
        import subprocess
        import sys
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--help"],
            cwd=ROOT, capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("--apply", result.stdout)
        self.assertIn("default is dry-run", result.stdout)


if __name__ == "__main__":
    unittest.main()
