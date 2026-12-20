# Staging provisioning and go-live checklist

This checklist is for an isolated staging environment only. It does not authorize
production changes, a merge, or a Render deployment.

## 0. Safety boundary

- [ ] Create a separate staging project/environment; do not reuse the live Render
      service, production database, production Redis, or production bot token.
- [ ] Keep the current live virtual-coin demo unchanged.
- [ ] Select a hosting setup that supports a public HTTPS WebSocket gateway, a
      public HTTPS gateway/API and a supervised single-process runtime. Use
      the combined Free staging profile only as disposable staging; do not
      alter the existing live service.
- [ ] Record the staging owner, region, provider, backup policy, and recovery
      contact before creating resources.
- [ ] Do not put credentials in GitHub, chat, source files, screenshots, or logs.

## 1. Provision isolated services

- [ ] Provision a dedicated PostgreSQL database with TLS required.
- [ ] Provision the dedicated Render Free Key Value instance for disposable staging only. Use its private internal URL; external access stays disabled. This Free profile has no internal TLS, separate ACL users, or persistence.
- [ ] Provision a staging-only Telegram bot and keep its token in the provider's
      secret manager.
- [ ] Provision one separate Free Web Service for the combined staging
      profile, using `python staging_launcher.py --role combined`.
- [ ] The combined process hosts the WebSocket gateway, authenticated shot
      API, world-tick loop, and outbox publisher. Do not create paid workers.
- [ ] Configure health checks, resource limits, logs, metrics, and alerts.

## 2. Prepare PostgreSQL

- [ ] Take and verify a fresh backup of the empty staging database.
- [ ] Apply migrations 001 through 015 in numerical order to staging only, using
      a migration-owner credential that is not used by any runtime process.
      Migrations 005 and 006 add arcade entity types and world lifecycle privileges;
      migration 007 adds outbox lease-token fencing; migration 008 grants the
      minimum account-provisioning INSERT privileges. Migrations 009–014 define
      and constrain the fish, golden fish, shark, strong scorpion, bomb, and
      scorpion virtual-coin reward profiles. Migration 015 adds the required
      world-tick entity lifecycle permissions.
- [ ] Create distinct PostgreSQL LOGIN roles for web, world tick, outbox, and shot command.
- [ ] Grant each login role membership in exactly one matching group role:
      `fish_web_runtime`, `fish_world_tick_runtime`, `fish_outbox_runtime`, or
      `fish_shot_runtime`.
- [ ] Do not make runtime roles schema owners or superusers; do not give them
      direct broad table grants.
- [ ] Verify positive and negative permissions using the actual login credentials.
      In particular, the coin ledger must remain append-only.
- [ ] Seed the initial shared-world row and fish using a reviewed, repeatable
      staging-only seed procedure.
- [ ] Verify backup restoration and document the recovery procedure.

## 3. Configure Render Free Key Value (staging-only exception)

- [ ] Keep external access disabled; do not add any public IP allow-list entries.
- [ ] Use the private internal `redis://red-<instance-id>:6379/0` URL only
      from services in the same Render workspace and Oregon region.
- [ ] For combined mode, set `WEB_REDIS_URL` on the staging service only.
      The same in-process broker is used by gateway/outbox; Render Free has no
      per-role Redis ACL boundary.
- [ ] Do not configure TLS or ACL expectations on this Free instance; those
      capabilities are unavailable on its internal connection.
- [ ] Confirm the broker is used only for transient Pub/Sub notifications.
      PostgreSQL remains the durable source of world state and outbox events.
- [ ] Verify clients recover from a Key Value restart by fetching a fresh
      authoritative PostgreSQL snapshot.
- [ ] Record that Free Key Value data is lost on restart/upgrade and this setup
      is not suitable for production.

## 4. Configure each process

- [ ] The combined service receives four distinct role-scoped URLs:
      `WEB_DATABASE_URL`, `WORLD_TICK_DATABASE_URL`,
      `OUTBOX_WORKER_DATABASE_URL`, and `SHOT_COMMAND_DATABASE_URL`.
- [ ] Set `WEB_REDIS_URL` to the private internal Render Free URL.
- [ ] Set `FISH_GAME_ENV=staging`, the staging-only bot token, exact HTTPS
      `STAGING_PUBLIC_ORIGIN`, and matching `ALLOWED_ORIGINS`.
- [ ] Run `python staging_preflight.py --role web` only for the legacy
      split-role setup; combined mode validates all four roles with
      `python staging_launcher.py --role combined` before constructing pools.
- [ ] Do not set generic `DATABASE_URL` or `REDIS_URL`. Redis URL is internal-only and unauthenticated for this Free staging exception.
- [ ] Run the role-specific preflight for all four roles before startup.
- [ ] Run exactly one combined service instance. Do not add replicas or
      automatic failover until distributed leader election/lease is implemented.

## 5. Staging acceptance tests

- [ ] Verify Telegram initData authentication with valid, expired, malformed,
      and tampered test cases; never expose the bot token to the browser.
- [ ] Verify WebSocket Origin checks and unauthenticated connection rejection.
- [ ] Verify shot API rejects missing, expired, and tampered Telegram initData,
      mismatched Origin, extra request fields, invalid shot values, and duplicate
      command IDs. Verify the actual shot login cannot update players or read
      private outbox/ledger rows.
- [ ] Verify snapshots, ordered events, duplicate/stale event handling, sequence
      gap recovery, reconnect, and broker-loss resynchronization.
- [ ] Verify the browser client against the staging gateway; keep it out of the
      live `index.html` until all checks pass.
- [ ] Verify worker restart behavior, outbox retry/lease behavior, graceful
      shutdown, and recovery after PostgreSQL/Redis interruption.
- [ ] Run measured load and failure tests, recording concurrency, latency,
      error rate, CPU, memory, database pool use, and Redis behavior.
- [ ] Do not claim a 100,000-player capacity until a representative test proves
      it with documented headroom and failure recovery.

## 6. Separate blockers before any production cutover

- [ ] The isolated shot-command API is implemented in the staging launcher,
      but still requires real staging credentials, effective-grant verification,
      HTTPS deployment, and end-to-end integration tests before use.
- [ ] The realtime browser client must be integrated and tested in staging;
      it is currently a separate module and is not connected to `index.html`.
- [ ] Define and test a SQLite-to-PostgreSQL migration/cutover plan, including
      write freeze or dual-write strategy, row-count and balance reconciliation,
      backup verification, and rollback.
- [ ] Review legal, licensing, payment, and consumer-protection requirements
      separately before considering any cash-value feature. This codebase
      currently supports virtual coins only.
- [ ] Obtain explicit owner approval before merging, deploying, changing the
      live service, or performing a production cutover.

## Current status

This is a preparation checklist, not evidence that infrastructure exists.
CI uses disposable test services; it does not provision or validate the actual
staging provider, staging login credentials, private-network Key Value restart recovery, backups,
or production-scale capacity.

Migrations 001–015 must be applied in numerical order. Migration 012 permits fish to
cross a narrow off-screen margin before the authoritative worker removes them;
migrations 013 and 014 enforce the bomb reward of 780 and scorpion reward of 120
virtual coins; migration 015 adds world-tick entity lifecycle permissions.
