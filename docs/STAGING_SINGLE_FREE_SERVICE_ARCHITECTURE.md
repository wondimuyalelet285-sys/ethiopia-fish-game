# Single Free Web Service staging architecture

## Decision

Use one dedicated Render Free Web Service for disposable staging. Do not modify
or redeploy the existing `ethiopia-fish-game` production/demo service.

The single staging process must host all player-facing and background runtime
components, while preserving separate PostgreSQL identities and connection
pools for each privilege boundary.

## Required runtime components

- WebSocket world gateway: `WEB_DATABASE_URL` + the private staging Redis URL.
- Authoritative world tick: `WORLD_TICK_DATABASE_URL`; hold the existing
  PostgreSQL advisory lock for the lifetime of the tick loop.
- Transactional outbox dispatcher: `OUTBOX_WORKER_DATABASE_URL` + a Redis
  client for publishing committed events.
- Shot and balance API: `SHOT_COMMAND_DATABASE_URL`; verify Telegram
  initData server-side and keep all coin accounting in PostgreSQL.

Each PostgreSQL role must have its own bounded pool. Never pass one role's
connection string to another component, and never replace the role-specific
credentials with a shared superuser or owner connection.

## HTTP composition

The shot API is extracted as `shot_command_router.py`; its authenticated
`/api/balance` and `/api/shoot` endpoints are mounted into the same FastAPI
application as the WebSocket gateway when a separate `shot_pool` is supplied.
The combined launcher creates four independent PostgreSQL pools and mounts
that router while preserving validation, origin checks, no-store responses,
bounded DB concurrency, and Telegram identity verification.

The combined `staging_launcher.py --role combined` profile validates all four
role-specific TLS PostgreSQL URLs, the private Render Redis URL, and the
staging Telegram/origin settings before constructing any adapter. Its single
lifespan opens all four pools, pings Redis, acquires the world-tick advisory
lock, starts exactly one world tick loop and one outbox worker, then drains
tasks and closes resources on shutdown. Startup fails closed and closes pools
already opened if a later startup step fails.

## Free Redis limitation

Render Free Key Value does not provide Redis TLS, separate ACL users, or
persistence. Keep it private-network-only with external access disabled and
use it only as transient Pub/Sub for disposable staging. PostgreSQL remains
the source of truth. This is not an acceptable production security profile.

Because the Free Redis instance has no per-role ACL identities, do not claim
that Redis access is isolated between gateway and outbox. Keep the Redis URL
out of logs and use separate client instances where useful, while documenting
that the underlying Free service has one shared access boundary.

## Environment and deployment guardrails

- Keep `FISH_GAME_ENV=staging` mandatory.
- Require exact staging origin allowlisting; reject the live Render hostname.
- Keep Telegram bot token staging-only; never print it.
- Keep all four PostgreSQL role-specific URLs distinct.
- Do not accept generic `DATABASE_URL` or a shared PostgreSQL owner URL.
- The staging launcher must validate every required role configuration before
  constructing any adapter.
- Keep the existing live Render service, its environment, and its deployment
  untouched.
- Do not create paid services or enable cash value, deposits, withdrawals, or
  payouts.

## Implementation and test sequence

1. Completed: shot endpoints extracted and mounted as an optional router with
   a separate shot-role pool; focused router tests exist.
2. Completed in code: combined runtime accepts four independent PostgreSQL
   pools and one private Redis broker.
3. Completed in code: combined lifespan opens/closes distinct pools, acquires
   the world advisory lock, and starts the world/outbox tasks.
4. Completed in code: `--role combined` launcher preflight checks all role
   credentials before adapter construction.
5. Added tests for combined preflight, launcher wiring/cleanup, and separate
   shot pool lifecycle. These tests still require a successful CI run.
6. Remaining: run and review the complete CI suite, then prepare a separate
   staging service configuration for review. Do not deploy without explicit
   approval.

## Non-goals

This Free staging profile is not production-ready, not persistent Redis
storage, not a 24/7 availability guarantee, and not a demonstrated
100,000-player capacity claim.
