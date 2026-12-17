import unittest
from unittest.mock import patch

from staging_telegram_bot_worker import (
    create_staging_dispatcher,
    load_staging_bot_config,
)


def valid_env():
    return {
        "FISH_GAME_ENV": "staging",
        "TELEGRAM_BOT_TOKEN": "123456:staging-token",
        "STAGING_PUBLIC_ORIGIN": "https://fish-staging.example.test",
        "STAGING_WEBAPP_URL": "https://fish-staging.example.test/staging-fish-arcade.html",
    }


class StagingTelegramBotWorkerTests(unittest.TestCase):
    def test_loads_staging_only_token_and_webapp_url(self):
        self.assertEqual(
            load_staging_bot_config(valid_env()),
            (
                "123456:staging-token",
                "https://fish-staging.example.test/staging-fish-arcade.html",
            ),
        )

    def test_rejects_non_staging_environment_or_missing_token(self):
        env = valid_env()
        env["FISH_GAME_ENV"] = "production"
        with self.assertRaisesRegex(RuntimeError, "FISH_GAME_ENV"):
            load_staging_bot_config(env)
        env = valid_env()
        env.pop("TELEGRAM_BOT_TOKEN")
        with self.assertRaisesRegex(RuntimeError, "dedicated staging"):
            load_staging_bot_config(env)

    def test_rejects_live_host_and_cross_origin_webapp(self):
        cases = [
            ("https://ethiopia-fish-game.onrender.com", "https://ethiopia-fish-game.onrender.com/game"),
            ("https://fish-staging.example.test", "https://other.example.test/game"),
            ("http://fish-staging.example.test", "http://fish-staging.example.test/game"),
            ("https://fish-staging.example.test", "https://fish-staging.example.test/game?token=secret"),
        ]
        for origin, page in cases:
            env = valid_env()
            env["STAGING_PUBLIC_ORIGIN"] = origin
            env["STAGING_WEBAPP_URL"] = page
            with self.subTest(origin=origin, page=page), self.assertRaises(RuntimeError):
                load_staging_bot_config(env)

    def test_dispatcher_registers_only_the_staging_start_router(self):
        dispatcher = create_staging_dispatcher(
            "https://fish-staging.example.test/staging-fish-arcade.html"
        )
        self.assertEqual(len(dispatcher.sub_routers), 1)
        self.assertEqual(
            dispatcher.sub_routers[0].name,
            "ethiopia-fish-game-staging-entry",
        )


if __name__ == "__main__":
    unittest.main()
