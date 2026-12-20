import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER_PATH = ROOT / "scripts" / "apply_staging_migrations.py"
SPEC = importlib.util.spec_from_file_location("staging_migration_runner", RUNNER_PATH)
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


class StagingMigrationRunnerTests(unittest.TestCase):
    def test_all_numbered_migrations_have_one_outer_transaction(self):
        migrations = runner.migration_files()
        self.assertEqual(len(migrations), 15)
        for migration in migrations:
            with self.subTest(migration=migration.name):
                sql = migration.read_text(encoding="utf-8")
                stripped = runner.strip_outer_transaction(sql, migration)
                self.assertTrue(stripped)
                self.assertNotIn("\nBEGIN;\n", "\n" + stripped + "\n")
                self.assertNotIn("\nCOMMIT;\n", "\n" + stripped + "\n")

    def test_rejects_missing_or_duplicate_transaction_markers(self):
        path = Path("sample.sql")
        for sql in (
            "SELECT 1;",
            "BEGIN;\nSELECT 1;",
            "BEGIN;\nCOMMIT;\nCOMMIT;",
            "COMMIT;\nBEGIN;",
        ):
            with self.subTest(sql=sql), self.assertRaises(SystemExit):
                runner.strip_outer_transaction(sql, path)

    def test_dry_run_is_default_and_requires_staging_environment(self):
        env = dict(os.environ)
        env.pop("FISH_GAME_ENV", None)
        env.pop("FISH_STAGING_DATABASE_URL", None)
        result = subprocess.run(
            [sys.executable, str(RUNNER_PATH)],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("set FISH_GAME_ENV=staging explicitly", result.stderr)

    def test_apply_flag_is_explicit(self):
        result = subprocess.run(
            [sys.executable, str(RUNNER_PATH), "--help"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("--apply", result.stdout)
        self.assertIn("default is dry-run", result.stdout)


if __name__ == "__main__":
    unittest.main()
