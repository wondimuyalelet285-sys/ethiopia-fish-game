import unittest

from staging_preflight import (
    PreflightError,
    validate_combined_staging_environment,
    validate_staging_environment,
)


def valid_env(role="web"):
    db_setting = {
        "web": "WEB_DATABASE_URL",
        "world-tick": "WORLD_TICK_DATABASE_URL",
        "outbox-worker": "OUTBOX_WORKER_DATABASE_URL",
        "shot-command": "SHOT_COMMAND_DATABASE_URL",
    }[role]
    redis_setting = {
        "web": "WEB_REDIS_URL",
        "outbox-worker": "OUTBOX_WORKER_REDIS_URL",
    }.get(role)
    env = {
        "FISH_GAME_ENV": "staging",
        db_setting: "postgresql://role_user:secret@db.example.test/game?sslmode=require",
    }
    if role in ("web", "shot-command"):
        env.update({
            "TELEGRAM_BOT_TOKEN": "123456:secret",
            "STAGING_PUBLIC_ORIGIN": "https://fish-staging.example.test",
            "ALLOWED_ORIGINS": "https://fish-staging.example.test",
        })
    if redis_setting:
        env[redis_setting] = "redis://red-staging-kv:6379/0"
    return env


class StagingPreflightTests(unittest.TestCase):
    def test_accepts_role_scoped_tls_credentials(self):
        for role in ("web", "world-tick", "outbox-worker", "shot-command"):
            with self.subTest(role=role):
                self.assertGreaterEqual(len(validate_staging_environment(valid_env(role), role=role)), 3)

    def test_requires_explicit_role(self):
        with self.assertRaisesRegex(PreflightError, "explicit role"):
            validate_staging_environment(valid_env())

    def test_rejects_missing_role_database_secret(self):
        env = valid_env()
        del env["WEB_DATABASE_URL"]
        with self.assertRaisesRegex(PreflightError, "WEB_DATABASE_URL"):
            validate_staging_environment(env, role="web")

    def test_rejects_missing_role_redis_secret(self):
        env = valid_env()
        del env["WEB_REDIS_URL"]
        with self.assertRaisesRegex(PreflightError, "WEB_REDIS_URL"):
            validate_staging_environment(env, role="web")

    def test_rejects_shared_database_or_redis_urls(self):
        for setting in ("DATABASE_URL", "REDIS_URL"):
            env = valid_env()
            env[setting] = "rediss://user:secret@redis.example.test:6379/0"
            with self.subTest(setting=setting), self.assertRaisesRegex(PreflightError, "Shared"):
                validate_staging_environment(env, role="web")

    def test_rejects_another_roles_database_or_redis_credential(self):
        for setting in ("WORLD_TICK_DATABASE_URL", "OUTBOX_WORKER_REDIS_URL"):
            env = valid_env()
            env[setting] = "credential-present"
            with self.subTest(setting=setting), self.assertRaisesRegex(PreflightError, "another role"):
                validate_staging_environment(env, role="web")

    def test_accepts_render_free_private_redis_without_acl(self):
        env = valid_env()
        env["WEB_REDIS_URL"] = "redis://red-staging-kv:6379/0"
        validate_staging_environment(env, role="web")

    def test_rejects_public_or_authenticated_redis_urls(self):
        for url in (
            "rediss://web:secret@cache.example.test:6379/0",
            "redis://user:secret@red-staging-kv:6379/0",
            "redis://cache.example.test:6379/0",
            "redis://ethiopia-fish-game.onrender.com:6379/0",
        ):
            env = valid_env()
            env["WEB_REDIS_URL"] = url
            with self.subTest(url=url), self.assertRaises(PreflightError):
                validate_staging_environment(env, role="web")

    def test_rejects_missing_telegram_secret_for_client_facing_roles(self):
        for role in ("web", "shot-command"):
            env = valid_env(role)
            del env["TELEGRAM_BOT_TOKEN"]
            with self.subTest(role=role), self.assertRaisesRegex(PreflightError, "TELEGRAM_BOT_TOKEN"):
                validate_staging_environment(env, role=role)

    def test_private_workers_do_not_require_telegram_or_frontend_secrets(self):
        for role in ("world-tick", "outbox-worker"):
            env = valid_env(role)
            for key in ("TELEGRAM_BOT_TOKEN", "STAGING_PUBLIC_ORIGIN", "ALLOWED_ORIGINS"):
                env.pop(key, None)
            with self.subTest(role=role):
                validate_staging_environment(env, role=role)

    def test_rejects_live_render_host(self):
        env = valid_env()
        env["STAGING_PUBLIC_ORIGIN"] = "https://ethiopia-fish-game.onrender.com"
        env["ALLOWED_ORIGINS"] = env["STAGING_PUBLIC_ORIGIN"]
        with self.assertRaisesRegex(PreflightError, "live Render"):
            validate_staging_environment(env, role="web")

    def test_rejects_live_render_hostname_with_trailing_dot(self):
        env = valid_env()
        env["STAGING_PUBLIC_ORIGIN"] = "https://ethiopia-fish-game.onrender.com."
        env["ALLOWED_ORIGINS"] = env["STAGING_PUBLIC_ORIGIN"]
        with self.assertRaisesRegex(PreflightError, "live Render"):
            validate_staging_environment(env, role="web")

    def test_rejects_non_staging_environment(self):
        env = valid_env()
        env["FISH_GAME_ENV"] = "production"
        with self.assertRaisesRegex(PreflightError, "exactly 'staging'"):
            validate_staging_environment(env, role="web")

    def test_rejects_origin_mismatch_or_extra_origins(self):
        env = valid_env()
        env["ALLOWED_ORIGINS"] += ",https://other.example.test"
        with self.assertRaisesRegex(PreflightError, "exact staging origin"):
            validate_staging_environment(env, role="web")

    def test_rejects_redis_without_render_internal_hostname(self):
        env = valid_env()
        env["WEB_REDIS_URL"] = "redis://cache.example.test:6379/0"
        with self.assertRaisesRegex(PreflightError, "internal Render Key Value"):
            validate_staging_environment(env, role="web")

    def test_rejects_postgres_without_tls(self):
        env = valid_env()
        env["WEB_DATABASE_URL"] = "postgresql://role:secret@db.example.test/game"
        with self.assertRaisesRegex(PreflightError, "require TLS"):
            validate_staging_environment(env, role="web")

    def test_rejects_duplicate_sslmode_even_if_one_value_is_secure(self):
        for duplicate in ("&sslmode=disable", "&sslmode="):
            env = valid_env()
            env["WEB_DATABASE_URL"] += duplicate
            with self.subTest(duplicate=duplicate), self.assertRaisesRegex(
                PreflightError, "exactly one secure sslmode"
            ):
                validate_staging_environment(env, role="web")

    def test_rejects_non_origin_url(self):
        env = valid_env()
        env["STAGING_PUBLIC_ORIGIN"] = "https://fish-staging.example.test/path"
        with self.assertRaisesRegex(PreflightError, "bare HTTPS origin"):
            validate_staging_environment(env, role="web")

    def test_rejects_malformed_origin_url_without_traceback(self):
        env = valid_env()
        env["STAGING_PUBLIC_ORIGIN"] = "https://[broken"
        with self.assertRaisesRegex(PreflightError, "STAGING_PUBLIC_ORIGIN is not a valid URL"):
            validate_staging_environment(env, role="web")

    def test_rejects_malformed_database_url_without_traceback(self):
        env = valid_env()
        env["WEB_DATABASE_URL"] = "postgresql://[broken/db?sslmode=require"
        with self.assertRaisesRegex(PreflightError, "WEB_DATABASE_URL is not a valid URL"):
            validate_staging_environment(env, role="web")


    def test_combined_profile_accepts_four_distinct_role_urls(self):
        env = {
            "FISH_GAME_ENV": "staging",
            "TELEGRAM_BOT_TOKEN": "123456:secret",
            "STAGING_PUBLIC_ORIGIN": "https://fish-staging.example.test",
            "ALLOWED_ORIGINS": "https://fish-staging.example.test",
            "WEB_REDIS_URL": "redis://red-staging-kv:6379/0",
            "WEB_DATABASE_URL": "postgresql://web:secret@db.example.test/game?sslmode=require",
            "WORLD_TICK_DATABASE_URL": "postgresql://world:secret@db.example.test/game?sslmode=require",
            "OUTBOX_WORKER_DATABASE_URL": "postgresql://outbox:secret@db.example.test/game?sslmode=require",
            "SHOT_COMMAND_DATABASE_URL": "postgresql://shot:secret@db.example.test/game?sslmode=require",
        }
        checks = validate_combined_staging_environment(env)
        self.assertTrue(any("four PostgreSQL roles" in item for item in checks))

    def test_combined_profile_rejects_duplicate_role_database_urls(self):
        env = {
            "FISH_GAME_ENV": "staging",
            "TELEGRAM_BOT_TOKEN": "123456:secret",
            "STAGING_PUBLIC_ORIGIN": "https://fish-staging.example.test",
            "ALLOWED_ORIGINS": "https://fish-staging.example.test",
            "WEB_REDIS_URL": "redis://red-staging-kv:6379/0",
            "WEB_DATABASE_URL": "postgresql://same:secret@db.example.test/game?sslmode=require",
            "WORLD_TICK_DATABASE_URL": "postgresql://same:secret@db.example.test/game?sslmode=require",
            "OUTBOX_WORKER_DATABASE_URL": "postgresql://outbox:secret@db.example.test/game?sslmode=require",
            "SHOT_COMMAND_DATABASE_URL": "postgresql://shot:secret@db.example.test/game?sslmode=require",
        }
        with self.assertRaisesRegex(PreflightError, "distinct connection URL"):
            validate_combined_staging_environment(env)

    def test_combined_profile_rejects_live_origin_and_shared_database_url(self):
        base = {
            "FISH_GAME_ENV": "staging",
            "TELEGRAM_BOT_TOKEN": "123456:secret",
            "STAGING_PUBLIC_ORIGIN": "https://fish-staging.example.test",
            "ALLOWED_ORIGINS": "https://fish-staging.example.test",
            "WEB_REDIS_URL": "redis://red-staging-kv:6379/0",
            "WEB_DATABASE_URL": "postgresql://web:secret@db.example.test/game?sslmode=require",
            "WORLD_TICK_DATABASE_URL": "postgresql://world:secret@db.example.test/game?sslmode=require",
            "OUTBOX_WORKER_DATABASE_URL": "postgresql://outbox:secret@db.example.test/game?sslmode=require",
            "SHOT_COMMAND_DATABASE_URL": "postgresql://shot:secret@db.example.test/game?sslmode=require",
        }
        for change in (
            {"STAGING_PUBLIC_ORIGIN": "https://ethiopia-fish-game.onrender.com",
             "ALLOWED_ORIGINS": "https://ethiopia-fish-game.onrender.com"},
            {"DATABASE_URL": "postgresql://owner:secret@db.example.test/game?sslmode=require"},
        ):
            env = {**base, **change}
            with self.subTest(change=change), self.assertRaises(PreflightError):
                validate_combined_staging_environment(env)



if __name__ == "__main__":
    unittest.main()
