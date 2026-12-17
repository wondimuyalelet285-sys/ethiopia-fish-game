import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from scripts.build_staging_frontend import build_frontend_package

from staging_telegram_entry import create_staging_telegram_router
from staging_telegram_bot_worker import (
    create_staging_dispatcher,
    load_staging_bot_config,
)


def valid_env():
    return {
        "FISH_GAME_ENV": "staging",
        "TELEGRAM_BOT_TOKEN": "123456:staging-token",
        "STAGING_PUBLIC_ORIGIN": "https://fish-staging.example.test",
        "STAGING_WEBAPP_URL": "https://fish-staging.example.test/",
    }


class StagingTelegramBotWorkerTests(unittest.TestCase):
    def test_loads_staging_only_token_and_webapp_url(self):
        self.assertEqual(
            load_staging_bot_config(valid_env()),
            (
                "123456:staging-token",
                "https://fish-staging.example.test/",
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
            "https://fish-staging.example.test/"
        )
        self.assertEqual(len(dispatcher.sub_routers), 1)
        self.assertEqual(
            dispatcher.sub_routers[0].name,
            "ethiopia-fish-game-staging-entry",
        )


    def test_frontend_build_output_and_bot_entry_share_the_root_url(self):
        repository_root = Path(__file__).resolve().parents[1]
        frontend_origin = "https://fish-ui-staging.example.test"
        build_env = {
            "STAGING_FRONTEND_ORIGIN": frontend_origin,
            "STAGING_SHOT_API_URL": "https://fish-shot-staging.example.test/api/shoot",
            "STAGING_GATEWAY_WSS_URL": "wss://fish-ws-staging.example.test/ws/world",
        }
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "published"
            build_frontend_package(repository_root, output, build_env)
            self.assertTrue((output / "index.html").is_file())
            published_html = (output / "index.html").read_text(encoding="utf-8")
            self.assertIn(
                'data-shot-endpoint="https://fish-shot-staging.example.test/api/shoot"',
                published_html,
            )
            self.assertIn(
                'data-world-socket="wss://fish-ws-staging.example.test/ws/world"',
                published_html,
            )
            self.assertNotIn("TELEGRAM_BOT_TOKEN", published_html)
            self.assertNotIn("staging-token", published_html)
            bot_env = valid_env()
            bot_env["STAGING_PUBLIC_ORIGIN"] = frontend_origin
            bot_env["STAGING_WEBAPP_URL"] = frontend_origin + "/"
            webapp_url = load_staging_bot_config(bot_env)[1]
            self.assertEqual(webapp_url, frontend_origin + "/")

            router = create_staging_telegram_router(webapp_url)
            handler = router.message.handlers[0].callback
            sent = {}

            async def answer(message_text, reply_markup=None):
                sent["text"] = message_text
                sent["reply_markup"] = reply_markup

            asyncio.run(handler(SimpleNamespace(answer=answer)))
            button = sent["reply_markup"].inline_keyboard[0][0]
            self.assertEqual(button.web_app.url, frontend_origin)
            self.assertIn("500 virtual coins", sent["text"])
            self.assertIn("no cash value", sent["text"])

if __name__ == "__main__":
    unittest.main()
