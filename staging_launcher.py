"""Dedicated launcher for isolated staging web and worker processes.

Secrets are read only from the process environment at startup, never printed.
This launcher is not imported by the live Render application.
"""
from __future__ import annotations

import argparse
import asyncio
import inspect
import os
from typing import Any

from staging_adapters import (
    create_staging_postgres_pool,
    create_staging_redis_broker,
)
from staging_preflight import (
    PreflightError,
    ROLE_DATABASE_SETTINGS,
    ROLE_REDIS_SETTINGS,
    validate_staging_environment,
    validate_combined_staging_environment,
)
from staging_runtime import create_staging_runtime_app
from staging_telegram_auth import verify_telegram_init_data
from shot_command_runtime import create_shot_command_app
from realtime_gateway import MAX_AUTH_MESSAGE_BYTES


PROCESS_ROLES = tuple(ROLE_DATABASE_SETTINGS)


def _close_broker_resource(broker: Any) -> None:
    close = getattr(broker, "aclose", None) or getattr(broker, "close", None)
    if not callable(close):
        return
    result = close()
    if inspect.isawaitable(result):
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            asyncio.run(result)
        else:
            loop.create_task(result)


def create_app(
    role: str,
    env: dict[str, str] | None = None,
    *,
    pool_factory: Any = create_staging_postgres_pool,
    broker_factory: Any = create_staging_redis_broker,
):
    """Construct the isolated staging app with only this role's credentials."""
    values = os.environ if env is None else env
    if role not in PROCESS_ROLES:
        raise ValueError("role must be web, world-tick, outbox-worker, or shot-command")

    validate_staging_environment(values, role=role)
    database_url = values[ROLE_DATABASE_SETTINGS[role]]
    pool = pool_factory(database_url)
    if role == "shot-command":
        bot_token = values["TELEGRAM_BOT_TOKEN"]
        origin = values["STAGING_PUBLIC_ORIGIN"].strip()
        verifier = lambda init_data: verify_telegram_init_data(init_data, bot_token, max_age_seconds=3600)
        try:
            return create_shot_command_app(
                pool=pool,
                verify_init_data=verifier,
                allowed_origins=(origin,),
            )
        except Exception:
            close_pool = getattr(pool, "close", None)
            if callable(close_pool):
                close_pool()
            raise

    broker = None
    if role != "world-tick":
        redis_url = values[ROLE_REDIS_SETTINGS[role]]
        try:
            broker = broker_factory(redis_url)
        except Exception:
            close = getattr(pool, "close", None)
            if callable(close):
                close()
            raise

    # Only client-facing roles need Telegram identity credentials. Private
    # workers must not receive the bot token or frontend origin.
    if role == "web":
        bot_token = values["TELEGRAM_BOT_TOKEN"]
        origin = values["STAGING_PUBLIC_ORIGIN"].strip()
        verifier = lambda init_data: verify_telegram_init_data(
            init_data, bot_token, max_age_seconds=3600
        )
        allowed_origins = (origin,)
    else:
        def verifier(_init_data):
            raise RuntimeError("Telegram verification is unavailable in private worker roles")
        allowed_origins = ()
    try:
        return create_staging_runtime_app(
            pool=pool,
            broker=broker,
            verify_init_data=verifier,
            allowed_origins=allowed_origins,
            env=values,
            run_world_tick=(role == "world-tick"),
            run_outbox_worker=(role == "outbox-worker"),
            enable_gateway=(role == "web"),
        )
    except Exception:
        close_pool = getattr(pool, "close", None)
        if callable(close_pool):
            close_pool()
        _close_broker_resource(broker)
        raise



def create_combined_app(
    env: dict[str, str] | None = None,
    *,
    pool_factory: Any = create_staging_postgres_pool,
    broker_factory: Any = create_staging_redis_broker,
):
    """Create one staging web process with four separate PostgreSQL role pools."""
    values = os.environ if env is None else env
    validate_combined_staging_environment(values)

    pools = {}
    broker = None
    try:
        pools["web"] = pool_factory(values["WEB_DATABASE_URL"])
        pools["world"] = pool_factory(values["WORLD_TICK_DATABASE_URL"])
        pools["outbox"] = pool_factory(values["OUTBOX_WORKER_DATABASE_URL"])
        pools["shot"] = pool_factory(values["SHOT_COMMAND_DATABASE_URL"])
        broker = broker_factory(values["WEB_REDIS_URL"])
        bot_token = values["TELEGRAM_BOT_TOKEN"]
        verifier = lambda init_data: verify_telegram_init_data(
            init_data, bot_token, max_age_seconds=3600
        )
        return create_staging_runtime_app(
            pool=pools["web"],
            world_pool=pools["world"],
            outbox_pool=pools["outbox"],
            shot_pool=pools["shot"],
            broker=broker,
            verify_init_data=verifier,
            allowed_origins=(values["STAGING_PUBLIC_ORIGIN"].strip(),),
            env=values,
            run_world_tick=True,
            run_outbox_worker=True,
            enable_gateway=True,
        )
    except Exception:
        for candidate in reversed(list(pools.values())):
            close_pool = getattr(candidate, "close", None)
            if callable(close_pool):
                close_pool()
        _close_broker_resource(broker)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="Run one isolated Ethiopia Fish Game staging process")
    parser.add_argument(
        "--role",
        required=True,
        choices=PROCESS_ROLES + ("combined",),
        help="web gateway, single authoritative world tick, outbox worker, or isolated shot command API",
    )
    args = parser.parse_args()

    try:
        checks = (validate_combined_staging_environment() if args.role == "combined"
                  else validate_staging_environment(role=args.role))
    except PreflightError as exc:
        print(f"STAGING LAUNCH BLOCKED: {exc}")
        return 2

    port_value = os.environ.get("PORT", "8000")
    try:
        port = int(port_value)
    except ValueError:
        print("STAGING LAUNCH BLOCKED: PORT must be an integer")
        return 2
    if not 1 <= port <= 65535:
        print("STAGING LAUNCH BLOCKED: PORT is outside the valid range")
        return 2

    print(f"Starting isolated staging role: {args.role}")
    for check in checks:
        print(f"- {check}")

    import uvicorn

    app = create_combined_app() if args.role == "combined" else create_app(args.role)
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=port,
        log_level="info",
        ws_max_size=MAX_AUTH_MESSAGE_BYTES,
        ws_max_queue=4,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
