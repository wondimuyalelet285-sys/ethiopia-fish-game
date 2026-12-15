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
- Both background workers are disabled by default. The launcher must opt in
  explicitly after assigning worker roles.
- Run the authoritative world tick in exactly one dedicated process. Starting
  one tick loop per web replica would advance the shared world multiple times;
  use distributed leader election/lease before allowing automatic failover.
- The outbox worker publishes committed events to Redis and uses the existing
  lease/retry behavior. It can be deployed as a separately managed worker; its
  PostgreSQL claim/lease logic supports concurrent workers.
- Shutdown requests cooperative stop, cancels and joins worker tasks, then
  closes Redis and PostgreSQL resources.

## Safety boundary

This is staging-only wiring. It does not provision infrastructure, create
secrets, apply migrations, seed the world, or deploy itself. Do not point it at
the live Render app or production databases. It is not deployed. A separate
staging launcher, schema/migration and seed process, health/metrics, smoke tests,
and measured load tests are still required before any capacity claim. The
100,000-player target remains unproven.
