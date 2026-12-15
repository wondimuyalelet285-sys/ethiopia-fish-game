# 100,000 simultaneous players in one shared Fish Arcade world

## Product requirement

The target is 100,000 players active at the same time in one shared, persistent Fish Arcade world. Players must not be split into separate independent matches or private rooms. They should participate in the same world and encounter the same world events and shared fish population, subject to a clear visibility/range rule.

A single shared world does not mean one server process or that every phone must render every other player. The backend must distribute the simulation while preserving one logical world.

## Honest capacity statement

The current application is a single FastAPI process using SQLite. SQLite on a local Render filesystem, process-local game state, and a small single web service are not a production architecture for 100,000 concurrent players. Do not advertise 100,000 concurrent capacity until production-equivalent load and failure tests demonstrate it.

## Target architecture: one logical world, distributed infrastructure

- Telegram Bot API: webhook delivery to stateless bot/web API instances. Keep update handling idempotent and acknowledge quickly; move slow work to a durable queue.
- Web/API tier: multiple stateless FastAPI instances behind a managed load balancer. Serve Mini App assets through a CDN.
- Identity: verify Telegram Mini App init data at every authenticated API boundary (or exchange it for a short-lived signed application session); never trust a user ID supplied by the browser. Enforce init-data age and replay/session policy.
- Primary database: managed PostgreSQL with connection pooling. Store player profiles, balances, bans, world events, shot ledger, idempotency keys, and audit records. Use migrations and backups; do not use local SQLite for production.
- Atomic economy: represent every coin movement as an append-only ledger entry. Apply shot debit and any reward in one database transaction, with a unique idempotency key and row-level locking/conditional update. Never calculate balances in the browser.
- Realtime gateway: horizontally scaled WebSocket gateways (or another measured realtime transport) with authenticated connections, heartbeats, backpressure, reconnect handling, and per-client message limits.
- Shared world simulation: maintain one authoritative logical world, with a single agreed world clock/event sequence. Distribute simulation work across cooperating simulation workers by spatial cells or entity partitions. These are infrastructure partitions, not separate player matches: crossing a cell boundary must not create a new game or isolate a player.
- Interest management: send each client only nearby/relevant fish, projectiles, effects, and player activity. Define and test visibility/range rules so the shared world remains coherent without broadcasting every event to all 100,000 clients.
- Consistency: use authoritative server-side validation for aim/fire intents, shot timing, coin cost, target state, hit resolution, and rewards. Clients never decide hit/miss or rewards. Use ordered events, ownership/leases for simulation partitions, and deterministic conflict handling where entities cross partitions.
- Redis: managed Redis for short-lived presence, rate limits, connection routing, and transient coordination/pub-sub. Redis is not the source of truth for coin balances or durable game outcomes.
- Background jobs: durable queue for notifications, leaderboard aggregation, analytics, and non-critical work. Keep request handlers bounded and retry-safe.
- Observability/security: structured logs, metrics, traces, error alerts, WAF/rate limits, secret manager, least-privilege credentials, TLS, dependency scanning, and admin audit logs.

## Capacity engineering

1. Define workload and service objectives: 100,000 concurrent connected players in the same logical world; expected shots/second per player; fish/entity count; event frequency; message size; acceptable latency; reconnect rate; and visibility radius.
2. Build a realistic load model. Test progressively (smoke, 1k, 5k, 10k, then higher) using production-equivalent Postgres, Redis, gateways, and simulation workers. Test bursts, reconnect storms, slow clients, hotspot areas, cross-partition fish movement, worker failure, and network partitions.
3. Measure separately: concurrent connections, inbound actions/second, simulation tick cost, outbound fan-out/messages per second, database transaction rate, and end-to-end shot feedback latency.
4. Scale gateways and simulation partitions horizontally. Avoid one global broadcast per game tick. Use spatial interest filtering, compact binary messages where justified, batching, and backpressure.
5. Use CDN caching for static assets; keep API payloads small; avoid high-frequency HTTP polling. Protect database writes with pooling and transaction limits.
6. Publish measured limits and bottlenecks. Do not jump directly to 100k concurrent players without intermediate test evidence and headroom.

## Required production configuration

- `DATABASE_URL`: managed PostgreSQL connection string (TLS enabled).
- `REDIS_URL`: managed Redis connection string with authentication/TLS.
- `BOT_TOKEN`, `WEBAPP_URL`, `ADMIN_ID`: secret/config values stored in the host's secret manager.
- Separate staging and production environments, independent bot tokens, and a database migration process.
- Durable storage/backups, point-in-time recovery, restore drills, and a rollback plan.
- Production hosting sized and load-tested for the target; the current Render Free service is only a demo environment.

## Migration sequence

1. Preserve the reference-video Fish Arcade gameplay and agree exact visual/gameplay acceptance criteria.
2. Replace SQLite persistence with PostgreSQL and add migrations, coin ledger, transaction safety, and idempotency.
3. Move bot webhook processing to stateless instances and a durable queue; add authentication, rate limiting, and observability.
4. Build the one-world authoritative simulation and horizontally scaled realtime gateways; partition simulation internally by spatial cells without splitting users into separate matches.
5. Add interest management, reconnect recovery, and consistent shared fish/event state across simulation workers.
6. Deploy staging, run automated correctness/security tests, then progressively load test and tune.
7. Release behind feature flags with canary rollout, monitoring, and rollback.
8. Only claim 100,000 simultaneous players after repeatable tests demonstrate the full shared-world workload with failure headroom.

## Current known gaps

- Current `main.py` initializes SQLite and uses synchronous SQLite calls inside async request handlers.
- Current shot endpoint does not implement a durable coin ledger, idempotency, or authoritative fish/target simulation.
- Current UI does not implement a shared synchronized world or scaled realtime connections.
- Current Render Free service is not a 100k-concurrent production deployment.
- UI-only pull request #4 is separate and is not a completed multiplayer or scalability implementation.
- This document is an architecture plan only; it does not implement or prove the target capacity.

## Acceptance criteria before public launch

- 100,000 concurrent players are connected to and interacting in one logical world, not separate independent matches.
- Shared world events and fish state remain coherent across simulation partitions and reconnects.
- No lost or duplicated coin transactions under retries and concurrent shots.
- Telegram identity validation and ban/rate-limit enforcement on every game action.
- Database backup and restore verified.
- Load tests meet agreed latency/error-rate targets at 100k concurrent players, with headroom and failure testing.
- Security review, abuse controls, monitoring, and incident/rollback runbooks completed.
- Legal review completed before any paid entry, cash-equivalent prizes, deposits, or withdrawals are enabled. Keep virtual-coin-only mode clearly non-cash until required permissions and payment arrangements are approved.
