"""Strict Telegram Web App initData HMAC verification for isolated staging.

The caller must load the bot token from a secret manager/environment. This
module never reads process environment or logs credentials.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any, Callable
from urllib.parse import parse_qsl


class TelegramInitDataError(ValueError):
    """Raised when Telegram Web App initData is invalid or expired."""


def verify_telegram_init_data(
    init_data: str,
    bot_token: str,
    *,
    now: int | None = None,
    max_age_seconds: int = 86_400,
    future_skew_seconds: int = 30,
    clock: Callable[[], float] = time.time,
) -> dict[str, Any]:
    """Verify Telegram's HMAC signature, auth_date, and serialized user.

    Returns the verified Telegram user object. The raw initData must be sent
    over TLS and must never be trusted based on browser-provided user fields.
    """
    if not isinstance(init_data, str) or not init_data or len(init_data) > 16_384:
        raise TelegramInitDataError("invalid initData")
    if not isinstance(bot_token, str) or not bot_token or len(bot_token) > 512:
        raise TelegramInitDataError("Telegram verifier is not configured")
    if type(max_age_seconds) is not int or not 1 <= max_age_seconds <= 604_800:
        raise ValueError("max_age_seconds must be between 1 and 604800")
    if type(future_skew_seconds) is not int or not 0 <= future_skew_seconds <= 300:
        raise ValueError("future_skew_seconds must be between 0 and 300")

    try:
        pairs = parse_qsl(
            init_data,
            keep_blank_values=True,
            strict_parsing=True,
            max_num_fields=64,
            encoding="utf-8",
            errors="strict",
        )
    except (ValueError, UnicodeError):
        raise TelegramInitDataError("invalid initData encoding") from None

    fields: dict[str, str] = {}
    for key, value in pairs:
        if not key or key in fields:
            raise TelegramInitDataError("duplicate or empty initData field")
        fields[key] = value

    supplied_hash = fields.pop("hash", None)
    if not isinstance(supplied_hash, str) or len(supplied_hash) != 64:
        raise TelegramInitDataError("missing initData signature")
    try:
        bytes.fromhex(supplied_hash)
    except ValueError:
        raise TelegramInitDataError("invalid initData signature") from None

    data_check_string = "\\n".join(
        f"{key}={value}" for key, value in sorted(fields.items())
    )
    secret_key = hmac.new(
        b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256
    ).digest()
    expected_hash = hmac.new(
        secret_key, data_check_string.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected_hash, supplied_hash.lower()):
        raise TelegramInitDataError("Telegram signature verification failed")

    try:
        auth_date = int(fields["auth_date"])
    except (KeyError, TypeError, ValueError):
        raise TelegramInitDataError("invalid Telegram auth_date") from None
    if auth_date <= 0:
        raise TelegramInitDataError("invalid Telegram auth_date")
    current_time = int(clock()) if now is None else now
    if type(current_time) is not int or current_time <= 0:
        raise ValueError("now must be a positive integer timestamp")
    age = current_time - auth_date
    if age > max_age_seconds or age < -future_skew_seconds:
        raise TelegramInitDataError("Telegram initData is expired or from the future")

    try:
        user = json.loads(fields["user"])
    except (KeyError, TypeError, ValueError):
        raise TelegramInitDataError("Telegram user data is missing or invalid") from None
    if not isinstance(user, dict) or type(user.get("id")) is not int or user["id"] <= 0:
        raise TelegramInitDataError("Telegram user identity is invalid")
    return user
