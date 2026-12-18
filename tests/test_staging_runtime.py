import asyncio
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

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
        self.closed = False

    async def aclose(self):
        self.closed = True
        await self.redis.aclose()

    async def publish(self, payload):
        return 1


class FakeCursor:
    def __init__(self, pool):
        self.pool = pool
        self.query = ""

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def execute(self, query, params=None):
        self.query = query
        self.pool.executed.append((query, params))

    def fetchone(self):
        if self.query.strip() == "SELECT 1":
            return (1,)
        return (self.pool.tick_lock_acquired,)


class FakeConnection:
    def __init__(self, pool):
        self.pool = pool

    def cursor(self):
        return FakeCursor(self.pool)

    def commit(self):
        self.pool.commits += 1


class FakeConnectionContext:
    def __init__(self, pool):
        self.pool = pool

    def __enter__(self):
        return FakeConnection(self.pool)

    def __exit__(self, *_args):
        self.pool.tick_lock_released += 1
        return None


class FakePool:
    def __init__(self, *, tick_lock_acquired=True):
        self.opened = False
        self.closed = False
        self.tick_lock_acquired = tick_lock_acquired
        self.tick_lock_released = 0
        self.commits = 0
        self.executed = []

    def open(self, *, wait=False):
        self.opened = True

    def close(self):
        self.closed = True

    def connection(self):
        if not self.opened:
            raise AssertionError("database must not be touched before pool startup")
        return FakeConnectionContext(self)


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

    def test_health_and_dependency_readiness_endpoints(self):
        app = create_staging_runtime_app(
            pool=FakePool(), broker=FakeBroker(),
            verify_init_data=lambda value: {"id": 1},
            allowed_origins=("https://staging.example.test",),
            env={"FISH_GAME_ENV": "staging", "STAGING_PUBLIC_ORIGIN": "https://staging.example.test"},
        )
        with TestClient(app) as client:
            self.assertEqual(client.get("/healthz").status_code, 200)
            response = client.get("/readyz")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["role"], "web")

    def test_mounted_player_api_responses_are_never_cached(self):
        shot_pool = FakePool()
        app = create_staging_runtime_app(
            pool=FakePool(),
            shot_pool=shot_pool,
            broker=FakeBroker(),
            verify_init_data=lambda value: {"id": 777},
            allowed_origins=("https://staging.example.test",),
            env={"FISH_GAME_ENV": "staging", "STAGING_PUBLIC_ORIGIN": "https://staging.example.test"},
        )
        with TestClient(app) as client:
            response = client.get("/api/balance", headers={"Origin": "https://staging.example.test"})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers["cache-control"], "no-store, private")
        self.assertEqual(response.headers["pragma"], "no-cache")

    def test_worker_runtime_does_not_expose_websocket_gateway(self):
        app = create_staging_runtime_app(
            pool=FakePool(),
            broker=None,
            verify_init_data=lambda value: {"id": 1},
            allowed_origins=("https://staging.example.test",),
            env={"FISH_GAME_ENV": "staging", "STAGING_PUBLIC_ORIGIN": "https://staging.example.test"},
            run_world_tick=True,
            enable_gateway=False,
        )
        self.assertEqual(app.state.fish_game_environment, "staging")
        self.assertEqual(app.state.staging_process_role, "worker")
        self.assertNotIn("/ws/world", [route.path for route in app.routes])

    def test_runtime_mounts_shot_router_only_when_separate_pool_is_supplied(self):
        shot_pool = FakePool()
        app = create_staging_runtime_app(
            pool=FakePool(),
            shot_pool=shot_pool,
            broker=FakeBroker(),
            verify_init_data=lambda value: {"id": 777},
            allowed_origins=("https://staging.example.test",),
            env={"FISH_GAME_ENV": "staging", "STAGING_PUBLIC_ORIGIN": "https://staging.example.test"},
        )
        paths = [route.path for route in app.routes]
        self.assertIn("/api/balance", paths)
        self.assertIn("/api/shoot", paths)
        self.assertFalse(shot_pool.opened)

    def test_runtime_rejects_reused_pool_across_database_roles(self):
        shared = FakePool()
        with self.assertRaisesRegex(ValueError, "distinct pool"):
            create_staging_runtime_app(
                pool=shared,
                shot_pool=shared,
                broker=FakeBroker(),
                verify_init_data=lambda value: {"id": 777},
                allowed_origins=("https://staging.example.test",),
                env={"FISH_GAME_ENV": "staging", "STAGING_PUBLIC_ORIGIN": "https://staging.example.test"},
            )

    def test_runtime_rejects_shot_pool_without_gateway(self):
        with self.assertRaisesRegex(ValueError, "shot_pool"):
            create_staging_runtime_app(
                pool=FakePool(),
                shot_pool=FakePool(),
                broker=None,
                verify_init_data=lambda value: {"id": 777},
                allowed_origins=("https://staging.example.test",),
                env={"FISH_GAME_ENV": "staging", "STAGING_PUBLIC_ORIGIN": "https://staging.example.test"},
                enable_gateway=False,
            )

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
        self.assertTrue(broker.closed)
        self.assertTrue(broker.redis.closed)

    async def test_lifespan_opens_and_closes_separate_shot_pool(self):
        web_pool = FakePool()
        shot_pool = FakePool()
        broker = FakeBroker()
        app = create_staging_runtime_app(
            pool=web_pool,
            shot_pool=shot_pool,
            broker=broker,
            verify_init_data=lambda value: {"id": 777},
            allowed_origins=("https://staging.example.test",),
            env={"FISH_GAME_ENV": "staging", "STAGING_PUBLIC_ORIGIN": "https://staging.example.test"},
        )
        async with app.router.lifespan_context(app):
            self.assertTrue(web_pool.opened)
            self.assertTrue(shot_pool.opened)
            self.assertFalse(shot_pool.closed)
        self.assertTrue(shot_pool.closed)
        self.assertTrue(web_pool.closed)

    async def test_combined_lifespan_opens_and_closes_all_four_role_pools(self):
        web_pool, world_pool, outbox_pool, shot_pool = (FakePool() for _ in range(4))
        broker = FakeBroker()
        app = create_staging_runtime_app(
            pool=web_pool,
            world_pool=world_pool,
            outbox_pool=outbox_pool,
            shot_pool=shot_pool,
            broker=broker,
            verify_init_data=lambda value: {"id": 777},
            allowed_origins=("https://staging.example.test",),
            env={"FISH_GAME_ENV": "staging", "STAGING_PUBLIC_ORIGIN": "https://staging.example.test"},
            tick_interval=0.05,
            run_world_tick=True,
            run_outbox_worker=True,
        )

        async def idle_worker(_worker, stop):
            await stop.wait()

        with (
            patch("staging_runtime.PostgresOutboxWorker.run", new=idle_worker),
            patch("staging_runtime.PostgresWorldService.tick", return_value={"sequence": 1}),
        ):
            async with app.router.lifespan_context(app):
                self.assertTrue(all(pool.opened for pool in (web_pool, world_pool, outbox_pool, shot_pool)))
                self.assertTrue(all(not pool.closed for pool in (web_pool, world_pool, outbox_pool, shot_pool)))
                self.assertEqual(app.state.staging_process_role, "web")

        self.assertTrue(all(pool.closed for pool in (web_pool, world_pool, outbox_pool, shot_pool)))
        self.assertTrue(broker.closed)

    async def test_redis_startup_failure_closes_opened_pool(self):
        pool = FakePool()
        broker = FakeBroker(fail_ping=True)
        app = self._app(pool, broker)
        with self.assertRaisesRegex(RuntimeError, "connection details"):
            async with app.router.lifespan_context(app):
                self.fail("lifespan must not start after failed Redis ping")
        self.assertTrue(pool.opened)
        self.assertTrue(pool.closed)
        self.assertTrue(broker.closed)
        self.assertTrue(broker.redis.closed)


class StagingWorldTickRecoveryTests(unittest.IsolatedAsyncioTestCase):

    async def test_world_tick_recovers_after_transient_database_error(self):
        pool = FakePool()
        app = create_staging_runtime_app(
            pool=pool,
            broker=None,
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
                self.assertEqual(pool.tick_lock_released, 0)
                lock_calls = [
                    (query, params) for query, params in pool.executed
                    if "pg_try_advisory_lock" in query
                ]
                self.assertEqual(len(lock_calls), 1)
                self.assertEqual(
                    lock_calls[0][1],
                    ("ethiopia-fish-world-tick:ethiopia-public-ocean",),
                )

        self.assertTrue(pool.closed)
        self.assertEqual(pool.tick_lock_released, 1)
        self.assertGreaterEqual(pool.commits, 2)
        unlock_calls = [
            (query, params) for query, params in pool.executed
            if "pg_advisory_unlock" in query
        ]
        self.assertEqual(len(unlock_calls), 1)
        self.assertEqual(
            unlock_calls[0][1],
            ("ethiopia-fish-world-tick:ethiopia-public-ocean",),
        )

    async def test_second_world_tick_worker_is_rejected_and_releases_resources(self):
        pool = FakePool(tick_lock_acquired=False)
        app = create_staging_runtime_app(
            pool=pool,
            broker=None,
            verify_init_data=lambda value: {"id": 1},
            allowed_origins=("https://staging.example.test",),
            env={
                "FISH_GAME_ENV": "staging",
                "STAGING_PUBLIC_ORIGIN": "https://staging.example.test",
            },
            run_world_tick=True,
            enable_gateway=False,
        )
        with self.assertRaisesRegex(RuntimeError, "another authoritative world tick worker"):
            async with app.router.lifespan_context(app):
                self.fail("a second world tick worker must not start")
        self.assertTrue(pool.closed)
        self.assertEqual(pool.tick_lock_released, 1)


if __name__ == "__main__":
    unittest.main()
