"""Explicitly isolated FastAPI factory for the shared-world staging gateway.

All infrastructure and identity dependencies are injected by the staging
launcher. Importing this module does not connect to PostgreSQL, Redis, or
Telegram, and it is not used by the live application.
"""
from __future__ import annotations

import os
from typing import Any, Callable, Iterable
from urllib.parse import urlparse

from fastapi import FastAPI

from realtime_gateway import install_world_websocket

LIVE_HOST = "ethiopia-fish-game.onrender.com"


class StagingAppConfigurationError(ValueError):
    """Raised when staging isolation or gateway dependencies are invalid."""


def create_staging_app(
    *,
    broker: Any,
    snapshot_loader: Callable[[], dict[str, Any]],
    verify_init_data: Callable[[str], dict[str, Any]],
    player_is_banned: Callable[[int], bool],
    allowed_origins: Iterable[str],
    env: dict[str, str] | None = None,
    world_id: str = "ethiopia-public-ocean",
    max_connections: int = 2000,
) -> FastAPI:
    """Build a staging-only app; callers must supply real staging adapters."""
    values = os.environ if env is None else env
    if values.get("FISH_GAME_ENV", "").strip().lower() != "staging":
        raise StagingAppConfigurationError("FISH_GAME_ENV must be exactly 'staging'")

    origin_value = values.get("STAGING_PUBLIC_ORIGIN", "").strip()
    try:
        origin = urlparse(origin_value)
        hostname = origin.hostname
    except ValueError:
        raise StagingAppConfigurationError("STAGING_PUBLIC_ORIGIN is not a valid URL") from None

    if (
        origin.scheme != "https"
        or not hostname
        or origin.username
        or origin.password
        or origin.path not in ("", "/")
        or origin.params
        or origin.query
        or origin.fragment
    ):
        raise StagingAppConfigurationError("STAGING_PUBLIC_ORIGIN must be a bare HTTPS origin")
    if hostname.rstrip(".").lower() == LIVE_HOST:
        raise StagingAppConfigurationError("Staging app cannot use the live Render host")

    origins = tuple(allowed_origins)
    if origins != (origin_value,):
        raise StagingAppConfigurationError(
            "allowed_origins must contain only the exact STAGING_PUBLIC_ORIGIN"
        )
    if not callable(snapshot_loader) or not callable(verify_init_data) or not callable(player_is_banned):
        raise StagingAppConfigurationError("staging auth, ban, and snapshot adapters are required")
    if broker is None:
        raise StagingAppConfigurationError("a staging Redis broker adapter is required")

    app = FastAPI(title="Ethiopia Fish Game — isolated staging")
    app.state.fish_game_environment = "staging"
    install_world_websocket(
        app,
        broker=broker,
        snapshot_loader=snapshot_loader,
        verify_init_data=verify_init_data,
        player_is_banned=player_is_banned,
        world_id=world_id,
        allowed_origins=origins,
        max_connections=max_connections,
    )
    return app
