"""Private long-polling worker for the dedicated staging Telegram bot.

Run as a private worker process with a staging-only bot token. It never
modifies the live webhook or imports the live application's main.py.
"""
from __future__ import annotations

import asyncio
import os
from urllib.parse import urlparse

from aiogram import Bot, Dispatcher

from staging_telegram_entry import create_staging_telegram_router

LIVE_HOST = "ethiopia-fish-game.onrender.com"


def load_staging_bot_config(env: dict[str, str] | None = None) -> tuple[str, str]:
    values = os.environ if env is None else env
    if values.get("FISH_GAME_ENV", "").strip().lower() != "staging":
        raise RuntimeError("FISH_GAME_ENV must be exactly 'staging'")
    token = values.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token or len(token) > 512 or ":" not in token:
        raise RuntimeError("A dedicated staging TELEGRAM_BOT_TOKEN is required")

    public_origin = values.get("STAGING_PUBLIC_ORIGIN", "").strip()
    webapp_url = values.get("STAGING_WEBAPP_URL", "").strip()
    try:
        origin = urlparse(public_origin)
        page = urlparse(webapp_url)
        origin_host = origin.hostname
        page_host = page.hostname
        _ = origin.port
        _ = page.port
    except ValueError:
        raise RuntimeError("Staging Telegram Web App URL configuration is invalid") from None

    if (
        origin.scheme != "https"
        or not origin_host
        or origin.username
        or origin.password
        or origin.path not in ("", "/")
        or origin.query
        or origin.fragment
        or origin_host.rstrip(".").lower() == LIVE_HOST
    ):
        raise RuntimeError("STAGING_PUBLIC_ORIGIN must be a non-live bare HTTPS origin")
    if (
        page.scheme != "https"
        or not page_host
        or page.username
        or page.password
        or page.query
        or page.fragment
        or page_host.rstrip(".").lower() == LIVE_HOST
        or page.scheme != origin.scheme
        or page.netloc.lower() != origin.netloc.lower()
        or not page.path.startswith("/")
    ):
        raise RuntimeError("STAGING_WEBAPP_URL must be an HTTPS page on STAGING_PUBLIC_ORIGIN")
    return token, webapp_url


def create_staging_dispatcher(webapp_url: str) -> Dispatcher:
    dispatcher = Dispatcher()
    dispatcher.include_router(create_staging_telegram_router(webapp_url))
    return dispatcher


async def run_staging_bot(token: str, webapp_url: str) -> None:
    dispatcher = create_staging_dispatcher(webapp_url)
    async with Bot(token=token) as bot:
        # Long polling is intentionally used by this private worker. It does
        # not configure a webhook and cannot replace the live bot's webhook.
        await dispatcher.start_polling(bot, allowed_updates=["message"])


def main() -> int:
    token, webapp_url = load_staging_bot_config()
    print("Starting private Ethiopia Fish Game staging Telegram bot worker.")
    asyncio.run(run_staging_bot(token, webapp_url))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
