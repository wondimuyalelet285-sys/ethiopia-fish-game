# 100,000-player scale plan

## Goal and honest capacity statement

The product goal is to support 100,000 registered Telegram users and a separately measured peak of concurrent players. These are different capacity targets. A 100,000-user registration count does not mean 100,000 simultaneous active game sessions.

The current application is a single FastAPI process using SQLite. SQLite on a local Render filesystem, process-local game state, and a single small web service are not a production architecture for this target. Do not advertise 100,000 concurrent players until load tests on production-equivalent infrastructure demonstrate it.

## Target architecture

- Telegram Bot API: webhook delivery to stateless bot/web API instances. Keep Telegram update handling idempotent and acknowledge quickly; move slow work to a queue.
- Web/API tier: multiple stateless FastAPI instances behind a managed load balancer. Serve the Mini App assets through a CDN.
- Identity: verify Telegram Mini App init data on every authenticated API boundary (or exchange it for a short-lived signed application session); never trust a user ID supplied by the browser. Enforce init-data age and replay/session policy.
- Primary database: managed PostgreSQL with connection pooling. Store player profiles, balances, bans, game rounds, shot ledger, idempotency keys, and audit records. Use migrations and backups; do not use local SQLite for production.
- Atomic economy: represent every coin movement as an append-only ledger entry. Apply a shot debit and any reward in one database transaction, with a unique idempotency key and row-level locking/conditional update. Never calculate balances in the browser.
- Cache/realtime: managed Redis for rate limits, short-lived sessions, matchmaking/room presence, and Pub/Sub or Streams. Redis is not the source of truth for coin balances.
- Game simulation: authoritative server-side game/round state. Clients send aim/fire intents; server validates timing, cost, target state, and reward. Do not let the client decide hit/miss or reward. Partition rooms/shards by room ID if a shared live arena is required.
- Background jobs: durable queue for notifications, leaderboard aggregation, analytics, and non-critical work. Keep request handlers bounded and retry-safe.
- Observability/security: structured logs, metrics, traces, error alerts, WAF/rate limits, secret manager, least-privilege credentials, TLS, dependency scanning, and admin audit logs.

## Capacity engineering

1. Define service-level objectives and workload before sizing: registered users, daily active users, peak concurrent sessions, shots/second per active user, room size, Telegram update rate, and acceptable latency.
2. Build a realistic load model. Run stepped load tests (smoke, 1k, 5k, 10k, then higher) against staging with production-equivalent Postgres/Redis and realistic game traffic. Test bursts, reconnect storms, slow clients, and instance failure.
3. Scale API instances horizontally based on CPU, memory, request latency, and queue depth. Scale database vertically/read replicas only for read-heavy workloads; protect writes with pooling and transaction limits.
4. Use CDN caching for static assets; compress responses; keep API payloads small; avoid polling at high frequency. Use WebSockets only where live shared-room behavior requires them and test connection fan-out separately.
5. Publish measured limits and bottlenecks. Do not jump directly to 100k concurrent users without intermediate test evidence.

## Required production configuration

- `DATABASE_URL`: managed PostgreSQL connection string (TLS enabled).
- `REDIS_URL`: managed Redis connection string with authentication/TLS.
- `BOT_TOKEN`, `WEBAPP_URL`, `ADMIN_ID`: secret/config values stored in the host's secret manager.
- Separate staging and production environments, independent bot tokens, and database migration process.
- Durable storage/backups, point-in-time recovery, restore drills, and a rollback plan.

## Migration sequence

1. Preserve the current game concept and agree the reference-video gameplay/features as acceptance criteria.
2. Replace SQLite persistence with PostgreSQL and add migrations, ledger, transaction safety, and idempotency.
3. Move bot webhook processing to stateless instances and a durable queue; add rate limiting and observability.
4. Add Redis-backed presence/rooms and authoritative game simulation for multiplayer.
5. Deploy staging, run automated correctness/security tests, then progressively load test and tune.
6. Release behind feature flags with canary rollout, monitoring, and rollback.
7. Only claim a capacity figure after repeatable load-test evidence.

## Current known gaps

- Current `main.py` initializes SQLite and uses synchronous SQLite calls inside async request handlers.
- Current shot endpoint uses server-side random hit/reward logic but has no idempotency key, durable coin ledger, or authoritative fish/target simulation.
- Current UI does not implement shared multiplayer rooms or synchronized fish positions.
- Current Render Free service is not a 100k-concurrent production deployment.
- The UI-only pull request #4 is separate and is not a completed multiplayer or scalability implementation.

## Acceptance criteria before public launch

- No lost or duplicated coin transactions under retries and concurrent shots.
- Telegram identity validation and ban/rate-limit enforcement on every game action.
- Database backup and restore verified.
- Load tests meet agreed latency/error-rate targets at the declared peak concurrency, with headroom and failure testing.
- Multiplayer rooms remain consistent through reconnects and instance restarts.
- Security review, abuse controls, monitoring, and incident/rollback runbooks completed.
- Legal review completed before any paid entry, cash-equivalent prizes, deposits, or withdrawals are enabled. The current virtual-coin-only mode must remain clearly non-cash until required permissions and payment arrangements are approved.
