# Staging deployment readiness

## Current status

The PostgreSQL, Redis, outbox, and authenticated WebSocket components are prototypes with passing automated integration tests. They are **not wired into `main.py`**, are not deployed, and are not ready to expose as a public game service. This checklist is the gate before any staging deployment.

The existing Render demo remains unchanged and uses its current SQLite/virtual-coin flow. Do not point load tests at it.

## Staging-only dependency set

Install `requirements-staging.txt` only in a separate staging environment. It layers the pinned PostgreSQL and Redis clients over the current application requirements. Keep staging credentials and Telegram test-account data out of Git and CI logs.

## Required implementation gates

- [ ] Create a separate staging project/environment; confirm its hostname is not the live Render hostname.
- [ ] Provision a dedicated PostgreSQL database and Redis instance. Use private networking where supported.
- [ ] Create separate least-privilege database roles for migrations and runtime. Apply all ordered PostgreSQL migrations to a disposable staging database, then grant only the permissions each service needs.
- [ ] Add a bounded PostgreSQL connection pool and TLS/credential handling; do not create an unbounded connection per WebSocket.
- [ ] Implement the production Telegram Web App `initData` verifier using the bot token from the secret manager; validate signature, `auth_date`, user ID, and expiry. Never accept a player ID supplied by the browser.
- [ ] Implement the ban lookup and snapshot loader against the staging PostgreSQL schema.
- [ ] Add an explicit staging-only FastAPI app factory that installs `install_world_websocket` with the verified auth adapter, ban lookup, snapshot loader, Redis broker, and exact allowed HTTPS origin.
- [ ] Add a dedicated worker entrypoint that constructs the PostgreSQL outbox dispatcher and Redis publisher, runs the worker, and shuts down cleanly.
- [ ] Add a controlled world bootstrap/seed procedure and a supervised world-tick process. Ensure only one authoritative tick scheduler owns each world.
- [ ] Configure `/healthz` as a process liveness check and `/readyz` as a dependency readiness check for PostgreSQL and (where used) Redis; verify failures return only a redacted 503. Add structured redacted logs, metrics, graceful WebSocket draining, and backup/restore verification.
- [ ] Verify that all balances and rewards remain virtual coins only. Do not enable deposits, withdrawals, paid entry, or cash-value rewards.
- [ ] Run the end-to-end staging smoke test before any k6 test; use dedicated test Telegram accounts and fresh initData.
- [ ] Obtain explicit approval before any public staging exposure, paid infrastructure change, merge, or deployment.

## Deployment topology (target, not yet implemented)

1. HTTPS/WSS gateway instances authenticate Telegram clients and serve snapshots.
2. PostgreSQL stores authoritative player, virtual-coin ledger, fish, world sequence, and transactional outbox state.
3. A dedicated worker publishes committed outbox events to Redis.
4. Redis distributes world events to gateway instances.
5. A supervised world-tick process advances the authoritative world and writes outbox events.

Redis Pub/Sub is at-most-once. The gateway must continue detecting sequence gaps and recovering from a fresh PostgreSQL snapshot. The outbox provides durable publication retries, not durable client delivery.

## Acceptance sequence

1. Unit and migration tests pass on a clean staging database.
2. One test account authenticates and receives a snapshot.
3. A virtual shot commits once; an identical retry returns the stored result without a second charge.
4. The committed event is published through the outbox and received by a WebSocket client.
5. Restart the worker and gateway; verify recovery, sequence continuity, and graceful reconnect.
6. Run k6 at 100 connections, inspect all metrics, then decide whether to proceed to 500. Continue only after each stage is reviewed.

A successful CI run or a successful 100-connection test does not establish 100,000-player capacity. Capacity requires measured multi-instance tests, failure testing, and infrastructure/cost planning.


- The world-fish coordinate constraints must include the off-screen margin from migration 012; otherwise continuous movement will fail when an entity crosses the visible edge.
