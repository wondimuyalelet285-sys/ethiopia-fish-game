# Isolated staging FastAPI app factory

## Purpose

`staging_app.py` provides an explicit app factory for installing the existing
authenticated shared-world WebSocket gateway in a separately configured
staging process. It is intentionally not imported by `main.py` and does not
change the current Render demo.

## Contract

The caller must inject:
- a Redis broker adapter;
- a PostgreSQL-backed snapshot loader;
- a server-side Telegram `initData` verifier;
- a PostgreSQL-backed ban lookup;
- exactly one HTTPS origin matching `STAGING_PUBLIC_ORIGIN`.

The factory requires `FISH_GAME_ENV=staging`, rejects the live Render hostname,
rejects origin mismatches, and does not create database or Redis connections.
The caller owns lifecycle management and must supply adapters connected only
to staging resources.

## Example shape

The following is an integration outline, not a runnable deployment command.
The adapters must be implemented and configured before the app can be exposed:

```python
from staging_app import create_staging_app

app = create_staging_app(
    broker=staging_redis_broker,
    snapshot_loader=staging_world_service.snapshot,
    verify_init_data=staging_telegram_verifier,
    player_is_banned=staging_player_is_banned,
    allowed_origins=[staging_public_origin],
)
```

Run the app only in a separate staging service with dedicated credentials.
Do not import this factory from the live app or point it at production
PostgreSQL, Redis, Telegram test data, or the live Render URL.

## Remaining blockers

This factory is an integration boundary, not a deployment-ready service.
Still required: bounded PostgreSQL connection pooling, concrete Telegram
verification adapter, ban and snapshot adapters, Redis client lifecycle,
migrations and least-privilege roles, worker entrypoint, authoritative
world-tick supervision, health/metrics/logging, staging smoke tests, and
explicit approval before public exposure or paid infrastructure.
