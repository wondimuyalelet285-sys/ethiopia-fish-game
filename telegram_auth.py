"""Verify Telegram Web App initData before trusting a player identity."""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl


class TelegramAuthError(ValueError):
    pass


def verify_init_data(init_data: str, bot_token: str, *, max_age_seconds: int = 3600,
                     now: int | None = None) -> dict:
    if not isinstance(init_data, str) or not init_data or len(init_data) > 8192:
        raise TelegramAuthError("invalid_init_data")
    if not isinstance(bot_token, str) or not bot_token:
        raise TelegramAuthError("bot_token_not_configured")
    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    except ValueError as exc:
        raise TelegramAuthError("malformed_init_data") from exc
    data = {}
    for key, value in pairs:
        if key in data:
            raise TelegramAuthError("duplicate_init_data_field")
        data[key] = value
    received_hash = data.pop("hash", None)
    if not received_hash or len(received_hash) != 64:
        raise TelegramAuthError("missing_or_invalid_hash")
    check_string = "\n".join(f"{key}={value}" for key, value in sorted(data.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    expected_hash = hmac.new(secret_key, check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_hash, received_hash):
        raise TelegramAuthError("telegram_signature_mismatch")
    try:
        auth_date = int(data["auth_date"])
        user = json.loads(data["user"])
        user_id = user["id"]
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise TelegramAuthError("missing_or_invalid_user") from exc
    current = int(time.time()) if now is None else int(now)
    if auth_date > current + 60 or current - auth_date > max_age_seconds:
        raise TelegramAuthError("telegram_auth_data_expired")
    if type(user_id) is not int or user_id <= 0:
        raise TelegramAuthError("invalid_telegram_user_id")
    username = user.get("username", "")
    if not isinstance(username, str):
        username = ""
    return {"user_id": user_id, "username": username[:64], "auth_date": auth_date}
