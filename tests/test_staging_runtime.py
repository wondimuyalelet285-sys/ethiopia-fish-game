import asyncio
import unittest
from unittest.mock import patch

from staging_runtime import create_staging_runtime_app


class FakeRedis:
    def __init__(self, fail_ping=False):
        self.fail_ping = fail_ping
        self.closed = False

    async def ping(self):
        if self.fail_ping:
            raise RuntimeError("connection details must not leak")
        return True

    async def aclose(self):
        self.closed = True


class FakeBroker:
    def __init__(self, fail_ping=False):
        self.redis = FakeRedis(fail_ping=fail_ping)

    async def publish(self, payload):
        return 1


class FakePool:
    def __init__(self):
        self.opened = False
        self.closed = False

    def open(self, *, wait=False):
        self.opened = True

    def close(self):
        self.closed = True

    def connection(self):
        raise AssertionError("database must not be touched during app construction")


class StagingRuntimeTests(unittest.TestCase):
    def test_runtime_wires_isolated_app_without_opening_connections(self):
        app = create_staging_runtime_app(
            pool=FakePool(),
            broker=FakeBroker(),
            verify_init_data=lambda value: {"id": 1},
            allowed_origins=("https://staging.example.test",),
            env={
                "FISH_GAME_ENV": "staging",
                "STAGING_PUBLIC_ORIGIN": "https://staging.example.test",
            },
            run_world_tick=False,
            run_outbox_worker=False,
        )
        self.assertEqual(app.state.fish_game_environment, "staging")
        self.assertTrue(callable(app.router.lifespan_context))
        self.assertIn("/ws/world", [route.path for route in app.routes])

    def test_worker_runtime_does_not_expose_websocket_gateway(self):
        app = create_staging_runtime_app(
            pool=FakePool(),
            broker=FakeBroker(),
            verify_init_data=lambda value: {"id": 1},
            allowed_origins=("https://staging.example.test",),
            env={"FISH_GAME_ENV": "staging", "STAGING_PUBLIC_ORIGIN": "https://staging.example.test"},
            run_world_tick=True,
            enable_gateway=False,
        )
        self.assertEqual(app.state.fish_game_environment, "staging")
        self.assertEqual(app.state.staging_process_role, "worker")
        self.assertNotIn("/ws/world", [route.path for route in app.routes])

    def test_runtime_rejects_unbounded_or_invalid_pool_shape(self):
        with self.assertRaisesRegex(ValueError, "PostgreSQL pool"):
            create_staging_runtime_app(
                pool=object(),
                broker=FakeBroker(),
                verify_init_data=lambda value: {"id": 1},
                allowed_origins=("https://staging.example.test",),
                env={
                    "FISH_GAME_ENV": "staging",
                    "STAGING_PUBLIC_ORIGIN": "https://staging.example.test",
                },
            )

    def test_runtime_rejects_too_fast_tick_interval(self):
        with self.assertRaisesRegex(ValueError, "tick_interval"):
            create_staging_runtime_app(
                pool=FakePool(),
                broker=FakeBroker(),
                verify_init_data=lambda value: {"id": 1},
                allowed_origins=("https://staging.example.test",),
                env={
                    "FISH_GAME_ENV": "staging",
                    "STAGING_PUBLIC_ORIGIN": "https://staging.example.test",
                },
                tick_interval=0.001,
            )


class StagingRuntimeLifecycleTests(unittest.IsolatedAsyncioTestCase):
    def _app(self, pool, broker):
        return create_staging_runtime_app(
            pool=pool,
            broker=broker,
            verify_init_data=lambda value: {"id": 1},
            allowed_origins=("https://staging.example.test",),
            env={
                "FISH_GAME_ENV": "staging",
                "STAGING_PUBLIC_ORIGIN": "https://staging.example.test",
            },
            run_world_tick=False,
            run_outbox_worker=False,
        )

    async def test_lifespan_opens_and_closes_resources(self):
        pool = FakePool()
        broker = FakeBroker()
        app = self._app(pool, broker)
        async with app.router.lifespan_context(app):
            self.assertTrue(pool.opened)
            self.assertFalse(pool.closed)
            self.assertIsNotNone(app.state.staging_repository)
        self.assertTrue(pool.closed)
        self.assertTrue(broker.redis.closed)

    async def test_redis_startup_failure_closes_opened_pool(self):
        pool = FakePool()
        broker = FakeBroker(fail_ping=True)
        app = self._app(pool, broker)
        with self.assertRaisesRegex(RuntimeError, "connection details"):
            async with app.router.lifespan_context(app):
                self.fail("lifespan must not start after failed Redis ping")
        self.assertTrue(pool.opened)
        self.assertTrue(pool.closed)
        self.assertTrue(broker.redis.closed)


class StagingWorldTickRecoveryTests(unittest.IsolatedAsyncioTestCase):

    async def test_world_tick_recovers_after_transient_database_error(self):
        pool = FakePool()
        broker = FakeBroker()
        app = create_staging_runtime_app(
            pool=pool,
            broker=broker,
            verify_init_data=lambda value: {"id": 1},
            allowed_origins=("https://staging.example.test",),
            env={
                "FISH_GAME_ENV": "staging",
                "STAGING_PUBLIC_ORIGIN": "https://staging.example.test",
            },
            tick_interval=0.05,
            run_world_tick=True,
            enable_gateway=False,
        )
        calls = []

        def flaky_tick(_service, dt):
            calls.append(dt)
            if len(calls) == 1:
                raise ConnectionError("database endpoint must not be logged")
            return {"sequence": len(calls)}

        with patch("staging_runtime.PostgresWorldService.tick", new=flaky_tick):
            async with app.router.lifespan_context(app):
                for _ in range(50):
                    if len(calls) >= 2:
                        break
                    await asyncio.sleep(0.01)
                self.assertGreaterEqual(len(calls), 2)

        self.assertTrue(pool.closed)
        self.assertTrue(broker.redis.closed)


if __name__ == "__main__":
    unittest.main()
