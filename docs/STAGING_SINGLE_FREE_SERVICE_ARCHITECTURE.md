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

Refactor the shot API into an APIRouter (or an equivalent router factory) so
its authenticated `/api/balance` and `/api/shoot` endpoints can be mounted
on the same FastAPI application as the WebSocket gateway. Keep its validation,
origin checks, no-store response headers, bounded DB concurrency, and
Telegram identity verification.

The single application lifespan must open every pool before serving traffic,
ping Redis, acquire the world-tick advisory lock, start exactly one world tick
loop and one outbox worker, then stop tasks and close every resource on
shutdown. Startup must fail closed and close resources already opened if any
later startup step fails.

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

1. Extract the shot endpoints into a router factory without changing API
   behavior; add isolated router tests.
2. Add a combined staging app factory that receives four independent pools,
   one private Redis broker, and one Telegram verifier.
3. Add a single lifespan supervisor with bounded startup/shutdown, world
   advisory lock, one tick loop, and one outbox worker.
4. Add launcher preflight for the combined profile. Validate all required
   environment keys before creating any pool or Redis client.
5. Add tests proving role-specific pools are never interchanged, duplicate
   world tick workers cannot start, startup failures close every opened
   resource, and shot routes remain authenticated and no-store.
6. Run the complete CI suite. Only after CI passes, prepare a separate staging
   service configuration for review. Do not deploy without explicit approval.

## Non-goals

This Free staging profile is not production-ready, not persistent Redis
storage, not a 24/7 availability guarantee, and not a demonstrated
100,000-player capacity claim.
