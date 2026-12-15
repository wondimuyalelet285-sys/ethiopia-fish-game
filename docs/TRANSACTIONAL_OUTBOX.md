# Transactional world-event outbox (prototype)

## Purpose

A successful shot or world tick updates authoritative PostgreSQL state and inserts its realtime event into `world_event_outbox` in the **same database transaction**. If the transaction rolls back, neither the game-state change nor its event is visible. This closes the crash window where the database commits but the process dies before attempting to publish to Redis.

## Apply in order

1. Back up the target database and provision a dedicated application role.
2. Apply `migrations/postgres/001_shared_world_ledger.sql`.
3. Apply `migrations/postgres/002_transactional_outbox.sql`.
4. Grant the dedicated application role the minimum required access. It needs `SELECT, INSERT, UPDATE` on `world_event_outbox` and `USAGE, SELECT` on `world_event_outbox_outbox_id_seq`; do not grant `DELETE` or `TRUNCATE`. The role also needs the existing game-table privileges required by the shot and world services.

These migrations are not applied to the live Render database. No production database has been provisioned by this prototype.

## Dispatch

`PostgresOutboxDispatcher` claims rows with `FOR UPDATE SKIP LOCKED`, assigns a lease, and calls an async publisher with a protocol-validated event envelope. For Redis, pass the existing `RedisWorldBroker.publish` method as the publisher callback. Run `dispatch_once()` repeatedly from a dedicated worker; do not start an unbounded worker inside each web request.

Successful publication is acknowledged with `published_at`. Failures clear the lease and schedule exponential retry (capped at five minutes). A process crash leaves the lease in place; after it expires, another worker can retry the row.

## Delivery guarantee and consumer behavior

Delivery is **at-least-once**, not exactly-once. If Redis accepts an event and the dispatcher crashes before the PostgreSQL acknowledgement, the same event can be published again. Consumers must deduplicate by `(world_id, sequence)` and ignore stale sequences. The WebSocket gateway already rejects duplicate/older sequence numbers and requests a fresh authoritative snapshot when it detects a gap.

`shot_resolved` payloads intentionally omit private coin balances and Telegram identifiers. `fish_moved` carries a bounded deterministic tick delta (`dt` and moved-fish count); clients can advance fish using the velocity values in their last authoritative snapshot. A snapshot remains the recovery mechanism after a sequence gap.

## Tests and limitations

CI applies both migrations to an isolated PostgreSQL service and tests atomic outbox writes, successful dispatch, failure/retry, and the existing PostgreSQL/Redis/WebSocket prototypes. The dispatcher is a prototype component: it is not yet wired into `main.py`, a production worker, Render, or a provisioned production Redis/PostgreSQL deployment. No 100,000-player capacity claim is made.
