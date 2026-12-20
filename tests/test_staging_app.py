import unittest

from staging_app import StagingAppConfigurationError, create_staging_app


ORIGIN = "https://fish-staging.example.test"


def dependencies():
    return {
        "broker": object(),
        "snapshot_loader": lambda: {"world_id": "ethiopia-public-ocean", "sequence": 0, "fish": []},
        "verify_init_data": lambda _raw: {"id": 123},
        "player_is_banned": lambda _user_id: False,
        "allowed_origins": [ORIGIN],
        "env": {
            "FISH_GAME_ENV": "staging",
            "STAGING_PUBLIC_ORIGIN": ORIGIN,
        },
    }


class StagingAppFactoryTests(unittest.TestCase):
    def test_builds_isolated_websocket_app_with_injected_adapters(self):
        app = create_staging_app(**dependencies())
        self.assertEqual(app.state.fish_game_environment, "staging")
        self.assertIn("/ws/world", {route.path for route in app.routes})

    def test_rejects_non_staging_environment(self):
        args = dependencies()
        args["env"]["FISH_GAME_ENV"] = "production"
        with self.assertRaisesRegex(StagingAppConfigurationError, "exactly 'staging'"):
            create_staging_app(**args)

    def test_rejects_live_render_hostname(self):
        args = dependencies()
        args["env"]["STAGING_PUBLIC_ORIGIN"] = "https://ethiopia-fish-game.onrender.com"
        args["allowed_origins"] = ["https://ethiopia-fish-game.onrender.com"]
        with self.assertRaisesRegex(StagingAppConfigurationError, "live Render"):
            create_staging_app(**args)

    def test_rejects_live_render_hostname_with_trailing_dot(self):
        args = dependencies()
        args["env"]["STAGING_PUBLIC_ORIGIN"] = "https://ethiopia-fish-game.onrender.com."
        args["allowed_origins"] = ["https://ethiopia-fish-game.onrender.com."]
        with self.assertRaisesRegex(StagingAppConfigurationError, "live Render"):
            create_staging_app(**args)

    def test_rejects_origin_mismatch_or_extra_origins(self):
        args = dependencies()
        args["allowed_origins"] = [ORIGIN, "https://other.example.test"]
        with self.assertRaisesRegex(StagingAppConfigurationError, "exact STAGING_PUBLIC_ORIGIN"):
            create_staging_app(**args)

    def test_rejects_missing_infrastructure_adapter(self):
        args = dependencies()
        args["broker"] = None
        with self.assertRaisesRegex(StagingAppConfigurationError, "Redis broker"):
            create_staging_app(**args)

    def test_rejects_malformed_origin(self):
        args = dependencies()
        args["env"]["STAGING_PUBLIC_ORIGIN"] = "https://[broken"
        with self.assertRaisesRegex(StagingAppConfigurationError, "not a valid URL"):
            create_staging_app(**args)


if __name__ == "__main__":
    unittest.main()
