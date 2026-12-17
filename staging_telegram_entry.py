"""Telegram /start entrypoint for the isolated Fish Game staging bot.

This router is deliberately separate from main.py and refuses the live app URL.
The caller supplies a dedicated staging HTTPS URL and registers the router on
a staging-only Dispatcher with a staging-only bot token.
"""
from __future__ import annotations

from urllib.parse import urlparse

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

LIVE_HOST = "ethiopia-fish-game.onrender.com"


def _validated_staging_url(webapp_url: str) -> str:
    if not isinstance(webapp_url, str) or not webapp_url.strip():
        raise ValueError("A staging Telegram Web App URL is required")
    value = webapp_url.strip()
    try:
        parsed = urlparse(value)
        hostname = parsed.hostname
        _ = parsed.port
    except ValueError:
        raise ValueError("Staging Web App URL is invalid") from None
    if (
        parsed.scheme != "https"
        or not hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or hostname.rstrip(".").lower() == LIVE_HOST
    ):
        raise ValueError("Staging bot requires a non-live HTTPS Web App URL")
    return value.rstrip("/")


def create_staging_telegram_router(webapp_url: str) -> Router:
    """Create a /start router that opens only the isolated staging game."""
    game_url = _validated_staging_url(webapp_url)
    router = Router(name="ethiopia-fish-game-staging-entry")

    @router.message(Command("start"))
    async def start_staging_game(message: Message) -> None:
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[[
                InlineKeyboardButton(
                    text="🐟 Play Ethiopia Fish Arcade",
                    web_app=WebAppInfo(url=game_url),
                )
            ]]
        )
        await message.answer(
            "🇪🇹 Welcome to Ethiopia Fish Arcade!\\n"
            "Open the shared ocean and play with 500 virtual coins.\\n"
            "Coins are for entertainment only and have no cash value.",
            reply_markup=keyboard,
        )

    return router
