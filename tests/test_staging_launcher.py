import unittest
from unittest.mock import patch

from staging_launcher import PROCESS_ROLES, create_app
from staging_preflight import PreflightError


def valid_env(role="web"):
    return {
        "FISH_GAME_ENV": "staging",
        "WEB_DATABASE_URL": "postgresql://web:secret@db.example.test/game?sslmode=require",
        "WORLD_TICK_DATABASE_URL": "postgresql://tick:secret@db.example.test/game?sslmode=require",
        "OUTBOX_WORKER_DATABASE_URL": "postgresql://outbox:secret@db.example.test/game?sslmode=require",
        "REDIS_URL": "rediss://:secret@redis.example.test:6379/0",
        "TELEGRAM_BOT_TOKEN": "123456:secret",
        "STAGING_PUBLIC_ORIGIN": "https://fish-staging.example.test",
        "ALLOWED_ORIGINS": "https://fish-staging.example.test",
    }


class FakeRedis:
    async def ping(self):
        return True


class FakeBroker:
    def __init__(self):
        self.redis = FakeRedis()


class FakePool:
    def close(self):
        self.closed = True


class StagingLauncherTests(unittest.TestCase):
    def test_only_explicit_process_roles_are_supported(self):
        self.assertEqual(PROCESS_ROLES, ("web", "world-tick", "outbox-worker"))
        for role in ("", "production", "all", "web,world-tick"):
            with self.subTest(role=role), self.assertRaises(ValueError):
                create_app(role, valid_env())

    def test_preflight_runs_before_creating_adapters(self):
        env = valid_env()
        env["FISH_GAME_ENV"] = "production"
        calls = []
        with self.assertRaises(PreflightError):
            create_app(
                "web", env,
                pool_factory=lambda url: calls.append(("pool", url)),
                broker_factory=lambda url: calls.append(("redis", url)),
            )
        self.assertEqual(calls, [])

    def test_each_role_receives_only_its_database_credential(self):
        for role, setting in (
            ("web", "WEB_DATABASE_URL"),
            ("world-tick", "WORLD_TICK_DATABASE_URL"),
            ("outbox-worker", "OUTBOX_WORKER_DATABASE_URL"),
        ):
            with self.subTest(role=role):
                env = valid_env(role)
                # Each process receives only its own DB credential.
                for other in set(("WEB_DATABASE_URL", "WORLD_TICK_DATABASE_URL", "OUTBOX_WORKER_DATABASE_URL")) - {setting}:
                    env.pop(other)
                pool_urls = []
                with patch("staging_launcher.create_staging_runtime_app", return_value="app"):
                    create_app(
                        role, env,
                        pool_factory=lambda url: (pool_urls.append(url) or FakePool()),
                        broker_factory=lambda url: FakeBroker(),
                    )
                self.assertEqual(pool_urls, [env[setting]])

    def test_shared_database_url_is_rejected_before_adapters(self):
        env = valid_env()
        env["DATABASE_URL"] = env["WEB_DATABASE_URL"]
        calls = []
        with self.assertRaisesRegex(PreflightError, "Shared DATABASE_URL is forbidden"):
            create_app(
                "web", env,
                pool_factory=lambda url: calls.append(url),
                broker_factory=lambda url: calls.append(url),
            )
        self.assertEqual(calls, [])

    def test_other_roles_database_credentials_are_rejected(self):
        env = valid_env()
        env.pop("WORLD_TICK_DATABASE_URL")
        with self.assertRaisesRegex(PreflightError, "another role"):
            create_app("web", env)

    def test_web_role_does_not_start_background_workers(self):
        env = valid_env()
        env.pop("WORLD_TICK_DATABASE_URL")
        env.pop("OUTBOX_WORKER_DATABASE_URL")
        pool, broker = FakePool(), FakeBroker()
        with patch("staging_launcher.create_staging_runtime_app", return_value="app") as runtime:
            result = create_app("web", env, pool_factory=lambda url: pool, broker_factory=lambda url: broker)
        self.assertEqual(result, "app")
        kwargs = runtime.call_args.kwargs
        self.assertFalse(kwargs["run_world_tick"])
        self.assertFalse(kwargs["run_outbox_worker"])
        self.assertEqual(kwargs["allowed_origins"], ("https://fish-staging.example.test",))

    def test_world_tick_role_enables_only_world_tick(self):
        env = valid_env()
        env.pop("WEB_DATABASE_URL")
        env.pop("OUTBOX_WORKER_DATABASE_URL")
        with patch("staging_launcher.create_staging_runtime_app", return_value="app") as runtime:
            create_app("world-tick", env, pool_factory=lambda url: FakePool(), broker_factory=lambda url: FakeBroker())
        kwargs = runtime.call_args.kwargs
        self.assertTrue(kwargs["run_world_tick"])
        self.assertFalse(kwargs["run_outbox_worker"])

    def test_outbox_role_enables_only_outbox_worker(self):
        env = valid_env()
        env.pop("WEB_DATABASE_URL")
        env.pop("WORLD_TICK_DATABASE_URL")
        with patch("staging_launcher.create_staging_runtime_app", return_value="app") as runtime:
            create_app("outbox-worker", env, pool_factory=lambda url: FakePool(), broker_factory=lambda url: FakeBroker())
        kwargs = runtime.call_args.kwargs
        self.assertFalse(kwargs["run_world_tick"])
        self.assertTrue(kwargs["run_outbox_worker"])

    def test_runtime_construction_failure_closes_unopened_pool(self):
        pool = FakePool()
        env = valid_env()
        env.pop("WORLD_TICK_DATABASE_URL")
        env.pop("OUTBOX_WORKER_DATABASE_URL")
        with patch("staging_launcher.create_staging_runtime_app", side_effect=RuntimeError("failed")):
            with self.assertRaisesRegex(RuntimeError, "failed"):
                create_app("web", env, pool_factory=lambda url: pool, broker_factory=lambda url: FakeBroker())
        self.assertTrue(pool.closed)


if __name__ == "__main__":
    unittest.main()
