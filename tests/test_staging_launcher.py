import unittest
from unittest.mock import patch

from staging_launcher import PROCESS_ROLES, create_app, create_combined_app, main
from staging_preflight import PreflightError


def valid_env(role="web"):
    db = {
        "web": "WEB_DATABASE_URL",
        "world-tick": "WORLD_TICK_DATABASE_URL",
        "outbox-worker": "OUTBOX_WORKER_DATABASE_URL",
        "shot-command": "SHOT_COMMAND_DATABASE_URL",
    }[role]
    redis = {
        "web": "WEB_REDIS_URL",
        "outbox-worker": "OUTBOX_WORKER_REDIS_URL",
    }.get(role)
    env = {
        "FISH_GAME_ENV": "staging",
        db: f"postgresql://{role}:secret@db.example.test/game?sslmode=require",
    }
    if role in ("web", "shot-command"):
        env.update({
            "TELEGRAM_BOT_TOKEN": "123456:secret",
            "STAGING_PUBLIC_ORIGIN": "https://fish-staging.example.test",
            "ALLOWED_ORIGINS": "https://fish-staging.example.test",
        })
    if redis:
        env[redis] = "redis://red-staging-kv:6379/0"
    return env


def valid_combined_env():
    return {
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

class FakeRedis:
    async def ping(self):
        return True


class FakeBroker:
    def __init__(self):
        self.redis = FakeRedis()

    def close(self):
        self.closed = True


class FakePool:
    def close(self):
        self.closed = True


class StagingLauncherTests(unittest.TestCase):
    def test_only_explicit_process_roles_are_supported(self):
        self.assertEqual(PROCESS_ROLES, ("web", "world-tick", "outbox-worker", "shot-command"))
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

    def test_each_role_receives_only_its_database_and_redis_credentials(self):
        for role, db_setting, redis_setting in (
            ("web", "WEB_DATABASE_URL", "WEB_REDIS_URL"),
            ("outbox-worker", "OUTBOX_WORKER_DATABASE_URL", "OUTBOX_WORKER_REDIS_URL"),
        ):
            with self.subTest(role=role):
                env = valid_env(role)
                pool_urls, redis_urls = [], []
                with patch("staging_launcher.create_staging_runtime_app", return_value="app"):
                    create_app(
                        role, env,
                        pool_factory=lambda url: (pool_urls.append(url) or FakePool()),
                        broker_factory=lambda url: (redis_urls.append(url) or FakeBroker()),
                    )
                self.assertEqual(pool_urls, [env[db_setting]])
                self.assertEqual(redis_urls, [env[redis_setting]])

    def test_shared_urls_are_rejected_before_adapters(self):
        for setting in ("DATABASE_URL", "REDIS_URL"):
            env = valid_env()
            env[setting] = "redis://red-staging-kv:6379/0"
            calls = []
            with self.subTest(setting=setting), self.assertRaisesRegex(PreflightError, "Shared"):
                create_app(
                    "web", env,
                    pool_factory=lambda url: calls.append(url),
                    broker_factory=lambda url: calls.append(url),
                )
            self.assertEqual(calls, [])

    def test_another_roles_credentials_are_rejected(self):
        env = valid_env()
        env["OUTBOX_WORKER_REDIS_URL"] = "redis://red-staging-kv:6379/0"
        with self.assertRaisesRegex(PreflightError, "another role"):
            create_app("web", env)

    def test_web_role_does_not_start_background_workers(self):
        env = valid_env()
        pool, broker = FakePool(), FakeBroker()
        with patch("staging_launcher.create_staging_runtime_app", return_value="app") as runtime:
            result = create_app("web", env, pool_factory=lambda url: pool, broker_factory=lambda url: broker)
        self.assertEqual(result, "app")
        kwargs = runtime.call_args.kwargs
        self.assertFalse(kwargs["run_world_tick"])
        self.assertFalse(kwargs["run_outbox_worker"])
        self.assertTrue(kwargs["enable_gateway"])
        self.assertEqual(kwargs["allowed_origins"], ("https://fish-staging.example.test",))

    def test_web_gateway_verifies_fresh_telegram_initdata_with_one_hour_max_age(self):
        env = valid_env("web")
        with patch("staging_launcher.create_staging_runtime_app", return_value="app") as runtime, \
             patch("staging_launcher.verify_telegram_init_data", return_value={"id": 777}) as verifier:
            create_app("web", env, pool_factory=lambda url: FakePool(),
                       broker_factory=lambda url: FakeBroker())
            runtime.call_args.kwargs["verify_init_data"]("signed-init-data")
        verifier.assert_called_once_with(
            "signed-init-data", env["TELEGRAM_BOT_TOKEN"], max_age_seconds=3600
        )

    def test_private_workers_do_not_receive_telegram_token_or_origin(self):
        for role in ("world-tick", "outbox-worker"):
            with self.subTest(role=role):
                env = valid_env(role)
                self.assertNotIn("TELEGRAM_BOT_TOKEN", env)
                self.assertNotIn("STAGING_PUBLIC_ORIGIN", env)
                with patch("staging_launcher.create_staging_runtime_app", return_value="app") as runtime:
                    create_app(role, env, pool_factory=lambda url: FakePool(),
                               broker_factory=lambda url: FakeBroker())
                self.assertEqual(runtime.call_args.kwargs["allowed_origins"], ())

    def test_world_tick_role_does_not_create_or_receive_redis(self):
        env = valid_env("world-tick")
        self.assertNotIn("WORLD_TICK_REDIS_URL", env)
        pool = FakePool()
        redis_calls = []
        with patch("staging_launcher.create_staging_runtime_app", return_value="app") as runtime:
            create_app("world-tick", env, pool_factory=lambda url: pool,
                       broker_factory=lambda url: redis_calls.append(url))
        self.assertEqual(redis_calls, [])
        self.assertIsNone(runtime.call_args.kwargs["broker"])

    def test_world_tick_role_enables_only_world_tick(self):
        with patch("staging_launcher.create_staging_runtime_app", return_value="app") as runtime:
            create_app("world-tick", valid_env("world-tick"), pool_factory=lambda url: FakePool(),
                       broker_factory=lambda url: FakeBroker())
        kwargs = runtime.call_args.kwargs
        self.assertTrue(kwargs["run_world_tick"])
        self.assertFalse(kwargs["run_outbox_worker"])
        self.assertFalse(kwargs["enable_gateway"])

    def test_outbox_role_enables_only_outbox_worker(self):
        with patch("staging_launcher.create_staging_runtime_app", return_value="app") as runtime:
            create_app("outbox-worker", valid_env("outbox-worker"), pool_factory=lambda url: FakePool(),
                       broker_factory=lambda url: FakeBroker())
        kwargs = runtime.call_args.kwargs
        self.assertFalse(kwargs["run_world_tick"])
        self.assertTrue(kwargs["run_outbox_worker"])
        self.assertFalse(kwargs["enable_gateway"])

    def test_shot_command_role_uses_only_its_database_and_does_not_create_redis(self):
        env = valid_env("shot-command")
        pool_urls, redis_urls = [], []
        with patch("staging_launcher.create_shot_command_app", return_value="shot-app") as shot_app:
            result = create_app(
                "shot-command", env,
                pool_factory=lambda url: (pool_urls.append(url) or FakePool()),
                broker_factory=lambda url: redis_urls.append(url),
            )
        self.assertEqual(result, "shot-app")
        self.assertEqual(pool_urls, [env["SHOT_COMMAND_DATABASE_URL"]])
        self.assertEqual(redis_urls, [])
        self.assertEqual(shot_app.call_args.kwargs["allowed_origins"], ("https://fish-staging.example.test",))

    def test_shot_command_verifies_fresh_telegram_initdata_with_one_hour_max_age(self):
        env = valid_env("shot-command")
        with patch("staging_launcher.create_shot_command_app", return_value="shot-app") as shot_app, \
             patch("staging_launcher.verify_telegram_init_data", return_value={"id": 777}) as verifier:
            create_app("shot-command", env, pool_factory=lambda url: FakePool())
            shot_app.call_args.kwargs["verify_init_data"]("signed-init-data")
        verifier.assert_called_once_with(
            "signed-init-data", env["TELEGRAM_BOT_TOKEN"], max_age_seconds=3600
        )

    def test_runtime_construction_failure_closes_pool_and_broker(self):
        pool, broker = FakePool(), FakeBroker()
        with patch("staging_launcher.create_staging_runtime_app", side_effect=RuntimeError("failed")):
            with self.assertRaisesRegex(RuntimeError, "failed"):
                create_app("web", valid_env(), pool_factory=lambda url: pool,
                           broker_factory=lambda url: broker)
        self.assertTrue(pool.closed)
        self.assertTrue(broker.closed)


    def test_combined_launcher_wires_four_distinct_pools_and_all_runtime_roles(self):
        env = valid_combined_env()
        created_urls = []
        pools = []

        def make_pool(url):
            created_urls.append(url)
            pool = FakePool()
            pools.append(pool)
            return pool

        broker = FakeBroker()
        with patch("staging_launcher.create_staging_runtime_app", return_value="combined-app") as runtime:
            result = create_combined_app(env, pool_factory=make_pool, broker_factory=lambda url: broker)

        self.assertEqual(result, "combined-app")
        self.assertEqual(created_urls, [
            env["WEB_DATABASE_URL"], env["WORLD_TICK_DATABASE_URL"],
            env["OUTBOX_WORKER_DATABASE_URL"], env["SHOT_COMMAND_DATABASE_URL"],
        ])
        kwargs = runtime.call_args.kwargs
        self.assertIs(kwargs["pool"], pools[0])
        self.assertIs(kwargs["world_pool"], pools[1])
        self.assertIs(kwargs["outbox_pool"], pools[2])
        self.assertIs(kwargs["shot_pool"], pools[3])
        self.assertTrue(kwargs["run_world_tick"])
        self.assertTrue(kwargs["run_outbox_worker"])
        self.assertTrue(kwargs["enable_gateway"])
        self.assertEqual(kwargs["allowed_origins"], (env["STAGING_PUBLIC_ORIGIN"],))

    def test_combined_launcher_validates_before_creating_resources(self):
        env = valid_combined_env()
        env["SHOT_COMMAND_DATABASE_URL"] = env["WEB_DATABASE_URL"]
        calls = []
        with self.assertRaisesRegex(PreflightError, "distinct connection URL"):
            create_combined_app(
                env,
                pool_factory=lambda url: calls.append(("pool", url)),
                broker_factory=lambda url: calls.append(("redis", url)),
            )
        self.assertEqual(calls, [])

    def test_combined_launcher_closes_all_resources_if_runtime_creation_fails(self):
        pools = [FakePool() for _ in range(4)]
        created = []
        broker = FakeBroker()

        def make_pool(_url):
            pool = pools[len(created)]
            created.append(pool)
            return pool

        with patch("staging_launcher.create_staging_runtime_app", side_effect=RuntimeError("failed")):
            with self.assertRaisesRegex(RuntimeError, "failed"):
                create_combined_app(
                    valid_combined_env(),
                    pool_factory=make_pool,
                    broker_factory=lambda _url: broker,
                )
        self.assertEqual(len(created), 4)
        self.assertTrue(all(pool.closed for pool in created))
        self.assertTrue(broker.closed)


    def test_invalid_port_is_rejected_before_creating_resources(self):
        env = valid_env("world-tick")
        env["PORT"] = "not-a-port"
        with (
            patch.dict("os.environ", env, clear=True),
            patch("sys.argv", ["staging_launcher.py", "--role", "world-tick"]),
            patch("staging_launcher.create_app") as create,
        ):
            self.assertEqual(main(), 2)
        create.assert_not_called()

    def test_out_of_range_port_is_rejected_before_creating_resources(self):
        env = valid_env("world-tick")
        env["PORT"] = "70000"
        with (
            patch.dict("os.environ", env, clear=True),
            patch("sys.argv", ["staging_launcher.py", "--role", "world-tick"]),
            patch("staging_launcher.create_app") as create,
        ):
            self.assertEqual(main(), 2)
        create.assert_not_called()


if __name__ == "__main__":
    unittest.main()
