import unittest
from types import SimpleNamespace

from staging_telegram_entry import create_staging_telegram_router


class StagingTelegramEntryTests(unittest.IsolatedAsyncioTestCase):
    def test_refuses_live_or_non_https_webapp_urls(self):
        for url in (
            "http://staging.example.com/game",
            "https://ethiopia-fish-game.onrender.com",
            "https://user:pass@staging.example.com/game",
            "https://staging.example.com/game?token=secret",
            "https://staging.example.com/game#fragment",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                create_staging_telegram_router(url)

    async def test_start_sends_staging_webapp_button_and_virtual_coin_notice(self):
        router = create_staging_telegram_router("https://fish-staging.example.com/game/")
        handler = router.message.handlers[0].callback
        sent = {}

        async def answer(text, reply_markup=None):
            sent["text"] = text
            sent["reply_markup"] = reply_markup

        await handler(SimpleNamespace(answer=answer))

        self.assertIn("500 virtual coins", sent["text"])
        self.assertIn("no cash value", sent["text"])
        button = sent["reply_markup"].inline_keyboard[0][0]
        self.assertEqual(button.text, "🐟 Play Ethiopia Fish Arcade")
        self.assertEqual(button.web_app.url, "https://fish-staging.example.com/game")


if __name__ == "__main__":
    unittest.main()
