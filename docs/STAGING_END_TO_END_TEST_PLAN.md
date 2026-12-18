# End-to-end staging verification plan

This plan applies only to the isolated staging deployment of PR #27. It is
not evidence that any cloud service has been provisioned or that a test has
passed. Do not merge the PR, deploy to the live Render service, or run these
steps against production without explicit approval.

## 1. Preconditions and safety gates

- [ ] PR #27 has been reviewed and the exact tested head SHA is recorded.
- [ ] Four isolated staging process roles are provisioned from the same reviewed
      commit: web gateway, shot-command API, one world-tick worker, and one
      outbox worker.
- [ ] A dedicated staging PostgreSQL database has all ordered migrations 001–014 applied
      in order and the staging world seeded. Verify the shot-command role's
      account-provisioning INSERT grants from migration 008.
- [ ] Four PostgreSQL LOGINs are verified against their intended group roles;
      no login is shared and no runtime login is elevated.
- [ ] Render Free Key Value is reachable only over the same-region private
      network; external access remains disabled. This Free staging exception
      has no internal TLS, separate ACL users, or persistence.
- [ ] The web gateway and outbox worker receive the same internal Key Value URL
      under separate role-specific settings; world-tick and shot-command
      processes receive no Redis credentials.
- [ ] PostgreSQL URLs require TLS. Every process has only its own
      role-scoped database credentials.
- [ ] `FISH_GAME_ENV=staging`; the exact HTTPS staging origin is used for both
      `STAGING_PUBLIC_ORIGIN` and `ALLOWED_ORIGINS`.
- [ ] The live host `https://ethiopia-fish-game.onrender.com` is not configured
      as a staging origin, callback, or API endpoint.
- [ ] A dedicated staging Telegram bot is used. Its token is stored only in the
      provider secret manager and is never included in browser assets, logs,
      screenshots, or this repository.
- [ ] Database backup and restore have been demonstrated on staging before
      player testing.

Stop immediately if any precondition is false or if a secret is exposed.

## 2. Automated checks on the reviewed commit

Run from a clean checkout with the project's documented staging dependencies:

```sh
python -m unittest discover -s tests -p 'test_*.py'
node --test tests/*.test.mjs
```

Record the commit SHA, runtime versions, command, exit code, and test summary.
Do not describe CI/unit tests as cloud integration or capacity tests.

## 3. Telegram identity and origin checks

Use the staging bot and launch the Mini App through Telegram (not by fabricating
browser identity fields).

- [ ] A valid, current Telegram `initData` authenticates successfully.
- [ ] A modified signature, wrong bot token, expired `auth_date`, future
      `auth_date`, duplicate field, missing hash, or malformed user is rejected.
- [ ] A browser-supplied Telegram user ID or cached `initDataUnsafe` is never
      accepted as identity.
- [ ] The server derives the player ID only from verified Telegram `initData`.
- [ ] Requests from any origin other than the exact staging origin are rejected.
- [ ] No bot token, raw initData, password, or full credential URL appears in
      application logs or browser network payloads beyond the required
      `X-Telegram-Init-Data` request header.

Expected behavior: invalid authentication returns 401; a disallowed Origin
returns 403. Do not weaken checks to make a test pass.

## 4. Shot-command API checks

Send requests only to the staging HTTPS host. Use a new UUID for each new shot.

- [ ] A valid request with normalized coordinates and integer amount 1–50 is
      accepted for a verified test player.
- [ ] Missing/invalid Telegram auth returns 401.
- [ ] Wrong Origin returns 403.
- [ ] Amount 0, 51, boolean, fractional, or string values are rejected.
- [ ] Coordinates outside 0–1, booleans, strings, NaN, and Infinity are rejected.
- [ ] Unknown request fields (including player ID, balance, fish ID, hit result,
      or reward) are rejected.
- [ ] Repeating the same command UUID for the same player does not debit or
      award twice; the persisted result is consistent.
- [ ] Reusing a command UUID for a different player is rejected or safely
      isolated according to the repository's idempotency contract.
- [ ] Insufficient virtual balance is rejected without a partial ledger write.
- [ ] Concurrent shots cannot create a negative balance or duplicate fish
      consumption/rewards.
- [ ] Database unavailable/timeout behavior returns a bounded service error
      without exposing SQL, connection strings, or stack traces.
- [ ] The in-flight limit is exercised safely and excess requests receive 429.

Verify persisted balances and ledger rows directly using a read-only operator
connection after each scenario. Never edit balances manually to force a pass.

## 5. Shared-world WebSocket checks

Connect at least two independent Telegram test accounts to the staging Mini
App. Authenticate each WebSocket using the documented auth frame and a fresh
valid initData value.

- [ ] Missing, malformed, duplicate-key, oversized, expired, and invalid auth
      frames are rejected.
- [ ] A valid client receives an initial authoritative snapshot.
- [ ] Both clients observe the same server-originated fish spawn, movement,
      expiry, and shot-resolution events.
- [ ] Event world ID and sequence numbers are valid and monotonic.
- [ ] A sequence gap or foreign-world event triggers the documented recovery
      behavior (fresh snapshot/reconnect); stale events are not silently
      applied.
- [ ] A banned test account is denied.
- [ ] A client cannot choose fish IDs, entity types, positions, velocities,
      rewards, or authoritative hit outcomes.
- [ ] Disconnect/reconnect does not create duplicate world workers or duplicate
      rewards.
- [ ] Slow or disconnected clients do not stall delivery to other clients.

Record connection counts, disconnect reasons, event sequence gaps, and
server-side resource use without recording personal initData.

## 6. Worker and Redis failure checks

Perform controlled fault injection only in staging, with an operator ready to
restore the service.

- [ ] Exactly one world-tick process is active. Confirm that a second instance
      is prevented operationally; there is no assumed leader election.
- [ ] Stopping the world-tick worker pauses authoritative world progression;
      restarting one worker resumes it without duplicate ticks/rewards.
- [ ] A committed outbox event is eventually published after a temporary Redis
      outage; uncommitted events are never published.
- [ ] Outbox retry/lease behavior recovers after worker restart without losing
      or double-applying a shot result.
- [ ] Render Free Key Value is treated as a transient Pub/Sub notification
      channel, not durable storage. After a controlled Key Value restart,
      clients reconnect and resynchronize from an authoritative PostgreSQL
      snapshot. Do not claim per-role ACL isolation on this Free profile.
      The world-tick and shot-command processes have no Redis connection.
- [ ] PostgreSQL or Redis connection loss is surfaced as a bounded unhealthy
      service state and recovers after dependencies return.

Do not simulate a second world-tick process in a shared/live environment.

## 7. Data integrity and restore

- [ ] Each successful shot has one authoritative ledger outcome and matching
      world/outbox event.
- [ ] Rejected shots do not change balance, ledger, fish state, or world
      sequence.
- [ ] Ledger rows are append-only for runtime roles; verify UPDATE/DELETE are
      denied using the actual service login.
- [ ] Web, tick, outbox, and shot-command database logins have only their
      intended effective privileges.
- [ ] Restore the staging backup into a separate disposable database and
      verify schema, world state, balances, ledger, and outbox consistency.

## 8. Load and capacity qualification

Do not claim 100,000 concurrent players from unit tests or a small staging
smoke test. Before any capacity claim:

1. Define measurable service objectives: successful shot latency, WebSocket
   event delivery latency, error rate, reconnect rate, and database pool wait.
2. Load-test in stages (for example 100, 500, 1,000, then higher concurrent
   clients) with realistic connection churn and shot rates.
3. Measure each process separately: CPU, memory, event-loop lag, open sockets,
   PostgreSQL connections/locks/slow queries, Redis throughput, outbox lag,
   and network egress.
4. Test reconnect storms, worker restart, database failover/restore, and
   dependency throttling.
5. Increase concurrency only while objectives remain within agreed limits.
   Stop on sustained errors, queue growth, database saturation, or resource
   exhaustion.
6. Document the tested peak, duration, workload profile, region, instance
   sizes, and observed limits. State 100,000-player capacity only if a
   representative test reaches it with acceptable objectives and headroom.

## 9. Evidence and release decision

Maintain a staging evidence record containing:
- tested PR head SHA and deployment identifiers;
- test date, region, process sizes, and dependency versions;
- pass/fail result and sanitized logs for every section above;
- backup/restore evidence and load-test measurements;
- unresolved defects, owners, and retest status.

Release gate: all security, identity, data-integrity, recovery, and agreed
performance checks must pass. Keep PR #27 draft and unmerged until review is
complete. Even after staging passes, a separate explicit approval is required
before any production merge, live deployment, or production data migration.

## Current status

This document is a test plan only. Cloud resources have not been provisioned,
the end-to-end tests above have not been run against real staging services,
and 100,000 concurrent-player capacity is not yet demonstrated.
