import unittest

from staging_runtime import create_staging_runtime_app


class FakeRedis:
    async def ping(self):
        return True


class FakeBroker:
    def __init__(self):
        self.redis = FakeRedis()

    async def publish(self, payload):
        return 1


class FakePool:
    def open(self, *, wait=False):
        pass

    def close(self):
        pass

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


if __name__ == "__main__":
    unittest.main()
