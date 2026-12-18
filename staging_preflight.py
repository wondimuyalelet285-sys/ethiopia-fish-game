"""Fail-closed environment validation for isolated staging processes.

This module never prints environment values or opens network connections.
"""
from __future__ import annotations

import argparse
import os
from urllib.parse import urlparse, parse_qs

LIVE_HOST = "ethiopia-fish-game.onrender.com"
ROLE_DATABASE_SETTINGS = {
    "web": "WEB_DATABASE_URL",
    "world-tick": "WORLD_TICK_DATABASE_URL",
    "outbox-worker": "OUTBOX_WORKER_DATABASE_URL",
    "shot-command": "SHOT_COMMAND_DATABASE_URL",
}
ROLE_REDIS_SETTINGS = {
    "web": "WEB_REDIS_URL",
    "outbox-worker": "OUTBOX_WORKER_REDIS_URL",
}


class PreflightError(ValueError):
    pass


def _parse_url(value: str, setting: str):
    try:
        parsed = urlparse(value.strip())
        _ = parsed.hostname
        return parsed
    except ValueError:
        raise PreflightError(f"{setting} is not a valid URL") from None


def validate_staging_environment(
    env: dict[str, str] | None = None, *, role: str | None = None
) -> list[str]:
    values = os.environ if env is None else env
    if role not in ROLE_DATABASE_SETTINGS:
        raise PreflightError("An explicit role is required: web, world-tick, outbox-worker, or shot-command")

    database_setting = ROLE_DATABASE_SETTINGS[role]
    redis_setting = ROLE_REDIS_SETTINGS.get(role)
    other_settings = [
        setting
        for mapping in (ROLE_DATABASE_SETTINGS, ROLE_REDIS_SETTINGS)
        for name, setting in mapping.items()
        if name != role and values.get(setting, "").strip()
    ]
    forbidden_shared = ("DATABASE_URL", "REDIS_URL")
    if any(values.get(setting, "").strip() for setting in forbidden_shared):
        raise PreflightError("Shared DATABASE_URL/REDIS_URL is forbidden; use role-specific settings")
    if other_settings:
        raise PreflightError("This process must not receive another role's database or Redis credential")

    required = ["FISH_GAME_ENV", database_setting]
    needs_telegram = role in ("web", "shot-command")
    if needs_telegram:
        required.extend(("TELEGRAM_BOT_TOKEN", "STAGING_PUBLIC_ORIGIN", "ALLOWED_ORIGINS"))
    if redis_setting is not None:
        required.append(redis_setting)
    missing = [key for key in required if not values.get(key, "").strip()]
    if missing:
        raise PreflightError("Missing required staging settings: " + ", ".join(missing))

    if values["FISH_GAME_ENV"].strip().lower() != "staging":
        raise PreflightError("FISH_GAME_ENV must be exactly 'staging'")

    if needs_telegram:
        origin_value = values["STAGING_PUBLIC_ORIGIN"].strip()
        origin = _parse_url(origin_value, "STAGING_PUBLIC_ORIGIN")
        if (
            origin.scheme != "https"
            or not origin.hostname
            or origin.username
            or origin.password
            or origin.path not in ("", "/")
            or origin.params
            or origin.query
            or origin.fragment
        ):
            raise PreflightError("STAGING_PUBLIC_ORIGIN must be a bare HTTPS origin")
        if origin.hostname.rstrip(".").lower() == LIVE_HOST:
            raise PreflightError("Staging origin must not point to the live Render host")

        allowed = [item.strip() for item in values["ALLOWED_ORIGINS"].split(",") if item.strip()]
        if allowed != [origin_value]:
            raise PreflightError("ALLOWED_ORIGINS must contain only the exact staging origin")

    database = _parse_url(values[database_setting], database_setting)
    if database.scheme not in ("postgres", "postgresql") or not database.hostname:
        raise PreflightError(f"{database_setting} must be a PostgreSQL connection URL")
    ssl_modes = parse_qs(database.query, keep_blank_values=True).get("sslmode", [])
    if len(ssl_modes) != 1 or ssl_modes[0].lower() not in ("require", "verify-ca", "verify-full"):
        raise PreflightError(f"{database_setting} must require TLS and contain exactly one secure sslmode")

    if redis_setting is not None:
        redis = _parse_url(values[redis_setting], redis_setting)
        # Render Free Key Value is reachable only over the workspace private
        # network using redis://, without TLS or per-role ACL users. Restrict
        # this staging-only mode to Render's internal red-* hostname.
        if (
            redis.scheme != "redis"
            or not redis.hostname
            or not redis.hostname.lower().startswith("red-")
            or redis.username
            or redis.password
        ):
            raise PreflightError(
                f"{redis_setting} must use the unauthenticated redis:// internal Render Key Value hostname"
            )

    checks = [
        "Environment is explicitly staging.",
        f"PostgreSQL credential is scoped to the {role} role.",
        "PostgreSQL connection URL requires TLS.",
    ]
    if needs_telegram:
        checks.extend((
            "Staging origin is HTTPS and separate from the live host.",
            "Allowed WebSocket origin matches the staging origin exactly.",
            "Required Telegram secret is present (value not displayed).",
        ))
    if redis_setting is not None:
        checks.append("Redis uses the private Render network; this Free staging instance has no TLS, ACL separation, or persistence.")
    return checks


COMBINED_DATABASE_SETTINGS = (
    "WEB_DATABASE_URL",
    "WORLD_TICK_DATABASE_URL",
    "OUTBOX_WORKER_DATABASE_URL",
    "SHOT_COMMAND_DATABASE_URL",
)


def validate_combined_staging_environment(env: dict[str, str] | None = None) -> list[str]:
    """Validate the one-service profile before creating any adapters."""
    values = os.environ if env is None else env
    required = [
        "FISH_GAME_ENV", "TELEGRAM_BOT_TOKEN", "STAGING_PUBLIC_ORIGIN",
        "ALLOWED_ORIGINS", "WEB_REDIS_URL", *COMBINED_DATABASE_SETTINGS,
    ]
    missing = [key for key in required if not values.get(key, "").strip()]
    if missing:
        raise PreflightError("Missing required combined staging settings: " + ", ".join(missing))
    if values["FISH_GAME_ENV"].strip().lower() != "staging":
        raise PreflightError("FISH_GAME_ENV must be exactly 'staging'")
    if any(values.get(key, "").strip() for key in ("DATABASE_URL", "REDIS_URL")):
        raise PreflightError("Shared DATABASE_URL/REDIS_URL is forbidden; use role-specific settings")

    origin_value = values["STAGING_PUBLIC_ORIGIN"].strip()
    origin = _parse_url(origin_value, "STAGING_PUBLIC_ORIGIN")
    if (
        origin.scheme != "https" or not origin.hostname or origin.username or origin.password
        or origin.path not in ("", "/") or origin.params or origin.query or origin.fragment
        or origin.hostname.rstrip(".").lower() == LIVE_HOST
    ):
        raise PreflightError("STAGING_PUBLIC_ORIGIN must be a separate bare HTTPS staging origin")
    allowed = [item.strip() for item in values["ALLOWED_ORIGINS"].split(",") if item.strip()]
    if allowed != [origin_value]:
        raise PreflightError("ALLOWED_ORIGINS must contain only the exact staging origin")

    database_urls = []
    for setting in COMBINED_DATABASE_SETTINGS:
        parsed = _parse_url(values[setting], setting)
        if parsed.scheme not in ("postgres", "postgresql") or not parsed.hostname:
            raise PreflightError(f"{setting} must be a PostgreSQL connection URL")
        ssl_modes = parse_qs(parsed.query, keep_blank_values=True).get("sslmode", [])
        if len(ssl_modes) != 1 or ssl_modes[0].lower() not in ("require", "verify-ca", "verify-full"):
            raise PreflightError(f"{setting} must require TLS and contain exactly one secure sslmode")
        database_urls.append(values[setting].strip())
    if len(set(database_urls)) != len(database_urls):
        raise PreflightError("Each PostgreSQL role must use a distinct connection URL")

    redis = _parse_url(values["WEB_REDIS_URL"], "WEB_REDIS_URL")
    if (
        redis.scheme != "redis" or not redis.hostname
        or not redis.hostname.lower().startswith("red-")
        or redis.username or redis.password
    ):
        raise PreflightError(
            "WEB_REDIS_URL must use the unauthenticated redis:// internal Render Key Value hostname"
        )
    return [
        "Environment is explicitly staging.",
        "All four PostgreSQL roles use distinct TLS-required connection URLs.",
        "Telegram credentials are present (value not displayed).",
        "Staging origin is HTTPS and separate from the live host.",
        "Redis uses private Render networking; Free Key Value has no TLS, ACL separation, or persistence.",
    ]



def main() -> int:
    parser = argparse.ArgumentParser(description="Validate one isolated staging process")
    parser.add_argument("--role", required=True, choices=tuple(ROLE_DATABASE_SETTINGS))
    args = parser.parse_args()
    try:
        checks = validate_staging_environment(role=args.role)
    except PreflightError as exc:
        print(f"STAGING PREFLIGHT FAILED: {exc}")
        return 1
    print("STAGING PREFLIGHT PASSED")
    for check in checks:
        print(f"- {check}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
