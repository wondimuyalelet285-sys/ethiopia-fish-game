# Isolated staging runtime

`staging_runtime.create_staging_runtime_app` wires the existing PostgreSQL
repository, authoritative world tick, transactional outbox dispatcher/worker,
Redis broker, and authenticated WebSocket app under one FastAPI lifespan.

## Startup and shutdown

- The launcher must create an unopened, bounded PostgreSQL pool and a TLS-only
  Redis broker using staging-only credentials.
- The launcher injects the Telegram initData verifier; this module never reads
  the bot token or any environment variable.
- Startup opens PostgreSQL, checks Redis with a bounded ping, then enables the
  repository and optional background workers.
- The world tick is configurable from 50 ms to 1 second and writes its event
  through the existing PostgreSQL outbox.
- The outbox worker publishes committed events to Redis and uses the existing
  lease/retry behavior.
- Shutdown requests cooperative stop, cancels and joins worker tasks, then
  closes Redis and PostgreSQL resources.

## Safety boundary

This is staging-only wiring. It does not provision infrastructure, create
secrets, apply migrations, seed the world, or deploy itself. Do not point it at
the live Render app or production databases. It is not deployed. A separate
staging launcher, schema/migration and seed process, health/metrics, smoke tests,
and measured load tests are still required before any capacity claim. The
100,000-player target remains unproven.
