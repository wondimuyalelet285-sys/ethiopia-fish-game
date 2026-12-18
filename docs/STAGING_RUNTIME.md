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

## Authoritative fish lifecycle

The single world-tick process moves existing entities continuously (without
wrapping them to the opposite edge), removes entities after they leave a small
off-screen margin or expire after 45 seconds, and creates up to four new
entities at a two-second spawn interval while keeping the world population
at or below 24. Spawned entities
are selected server-side from a fixed staging profile: ordinary fish, golden
fish (80 virtual coins), and non-rewarding shark, scorpion, and bomb hazards.
The browser cannot choose entity IDs, types, positions, velocities, or rewards.

Movement, removal, and spawn events are written to the transactional outbox
with increasing per-world sequence numbers in the same PostgreSQL transaction
as the world changes. Migration 006 expands the event allowlist and grants
the dedicated world-tick role only the INSERT/DELETE permissions needed for
this lifecycle. Apply migrations 001-006 only to disposable/staging databases.


The PostgreSQL coordinate constraint allows a 0.25 normalized off-screen margin so a maximum one-second movement tick can cross the 0.12 removal threshold without violating the database constraint before cleanup.


Each four-entity wave rotates its members across left, right, top and bottom entry edges so fish can enter the shared ocean from all directions within the same spawn wave.
