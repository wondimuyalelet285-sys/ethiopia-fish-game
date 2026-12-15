import unittest

from staging_preflight import PreflightError, validate_staging_environment


def valid_env():
    return {
        "FISH_GAME_ENV": "staging",
        "DATABASE_URL": "postgresql://staging:secret@db.example.test/game?sslmode=require",
        "REDIS_URL": "rediss://:secret@redis.example.test:6379/0",
        "TELEGRAM_BOT_TOKEN": "123456:secret",
        "STAGING_PUBLIC_ORIGIN": "https://fish-staging.example.test",
        "ALLOWED_ORIGINS": "https://fish-staging.example.test",
    }


class StagingPreflightTests(unittest.TestCase):
    def test_accepts_isolated_tls_staging_configuration(self):
        self.assertEqual(len(validate_staging_environment(valid_env())), 5)

    def test_rejects_missing_required_secret(self):
        env = valid_env()
        del env["TELEGRAM_BOT_TOKEN"]
        with self.assertRaisesRegex(PreflightError, "TELEGRAM_BOT_TOKEN"):
            validate_staging_environment(env)

    def test_rejects_live_render_host(self):
        env = valid_env()
        env["STAGING_PUBLIC_ORIGIN"] = "https://ethiopia-fish-game.onrender.com"
        env["ALLOWED_ORIGINS"] = env["STAGING_PUBLIC_ORIGIN"]
        with self.assertRaisesRegex(PreflightError, "live Render"):
            validate_staging_environment(env)

    def test_rejects_non_staging_environment(self):
        env = valid_env()
        env["FISH_GAME_ENV"] = "production"
        with self.assertRaisesRegex(PreflightError, "exactly 'staging'"):
            validate_staging_environment(env)

    def test_rejects_origin_mismatch_or_extra_origins(self):
        env = valid_env()
        env["ALLOWED_ORIGINS"] += ",https://other.example.test"
        with self.assertRaisesRegex(PreflightError, "exact staging origin"):
            validate_staging_environment(env)

    def test_rejects_plaintext_redis(self):
        env = valid_env()
        env["REDIS_URL"] = "redis://redis.example.test:6379/0"
        with self.assertRaisesRegex(PreflightError, "rediss"):
            validate_staging_environment(env)

    def test_rejects_postgres_without_tls(self):
        env = valid_env()
        env["DATABASE_URL"] = "postgresql://staging:secret@db.example.test/game"
        with self.assertRaisesRegex(PreflightError, "require TLS"):
            validate_staging_environment(env)

    def test_rejects_duplicate_sslmode_even_if_one_value_is_secure(self):
        env = valid_env()
        env["DATABASE_URL"] += "&sslmode=disable"
        with self.assertRaisesRegex(PreflightError, "exactly one TLS sslmode"):
            validate_staging_environment(env)

    def test_rejects_non_origin_url(self):
        env = valid_env()
        env["STAGING_PUBLIC_ORIGIN"] = "https://fish-staging.example.test/path"
        with self.assertRaisesRegex(PreflightError, "bare HTTPS origin"):
            validate_staging_environment(env)

    def test_rejects_malformed_origin_url_without_traceback(self):
        env = valid_env()
        env["STAGING_PUBLIC_ORIGIN"] = "https://[broken"
        with self.assertRaisesRegex(PreflightError, "STAGING_PUBLIC_ORIGIN is not a valid URL"):
            validate_staging_environment(env)

    def test_rejects_malformed_database_url_without_traceback(self):
        env = valid_env()
        env["DATABASE_URL"] = "postgresql://[broken/db?sslmode=require"
        with self.assertRaisesRegex(PreflightError, "DATABASE_URL is not a valid URL"):
            validate_staging_environment(env)


if __name__ == "__main__":
    unittest.main()
