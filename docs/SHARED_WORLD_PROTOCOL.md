# Shared-world realtime protocol (100,000 concurrent players)

## Non-negotiable product behavior

There is one logical public world. Players are not assigned to separate matches. A player may only receive nearby entities and effects, but those entities belong to the same authoritative world and world timeline. Spatial cells are an internal scaling technique, never separate game rooms.

## Client/server contract

Clients send intent, never outcomes:

- `join_world`: authenticated connection asks to join the public world.
- `input`: aim direction and input sequence number.
- `fire`: client shot ID, aim direction, selected virtual-coin amount, and last acknowledged world sequence.
- `ack`: last server sequence processed by the client.
- `resume`: reconnect token plus last acknowledged sequence.

Server-originated messages:

- `world_snapshot`: initial nearby state plus global world sequence and server tick.
- `world_delta`: ordered changes since a sequence number.
- `shot_result`: authoritative accepted/rejected result, debit, reward, balance version, and resulting world sequence.
- `world_event`: shared event such as a fish spawn, movement phase, or world-wide event.
- `resync_required`: client is too far behind and must receive a fresh snapshot.

All messages must be versioned. Validate payload size, numeric bounds, sequence monotonicity, authentication, and rate limits.

## One-world simulation model

- Assign one stable `world_id` to the public world; do not create per-player match IDs.
- Maintain a monotonically increasing world event sequence and authoritative simulation tick.
- Divide the map into spatial cells for internal worker ownership. Each cell has a lease/owner and an explicit boundary protocol.
- Entities crossing a cell boundary transfer ownership with a versioned handoff; they remain the same entity with the same entity ID.
- Resolve cross-cell shots and collisions through an authoritative coordinator/ownership check so two workers cannot award the same target twice.
- Use interest management: a client subscribes to the cells intersecting its view plus a tested buffer. Cell subscriptions only filter traffic; they do not isolate gameplay.
- Broadcast global events through a compact event stream; do not broadcast every fish coordinate to every connection on every tick.

## Correctness and economy

- Every client fire request has a globally unique idempotency key scoped to the authenticated player.
- The server validates player state, fire cooldown, selected amount (1–50 only if retained as a confirmed game rule), and available virtual coins.
- Resolve the target against authoritative server state. The client cannot report a hit, target value, or reward.
- Commit debit, reward, and shot result atomically in PostgreSQL. A retry with the same idempotency key returns the original result and cannot charge or reward twice.
- A target can be consumed/rewarded only once. Use entity versioning and transactional reward claims.
- Redis may route presence and transient messages, but durable balances, shot results, and world event records belong in PostgreSQL or a durable event log.

## Load and resilience tests

Measure and test separately:

1. 100,000 authenticated concurrent WebSocket connections.
2. Input and fire requests per second at realistic player activity rates.
3. Outbound messages/second after spatial interest filtering.
4. Simulation tick duration and p95/p99 action-to-result latency.
5. Reconnect storms and snapshot recovery.
6. Hotspots where many players target the same fish.
7. Fish crossing cell boundaries during concurrent shots.
8. Gateway loss, simulation-worker loss, Redis interruption, and database failover.
9. Duplicate/reordered messages, malicious client payloads, and replayed shot IDs.

A successful connection test alone is not proof that the shared game simulation supports 100,000 players. The full workload and failure tests must pass with documented headroom.

## Current implementation status

This is a protocol specification, not running code. The current app still uses SQLite, has no realtime gateway, no authoritative fish entity simulation, and no shared-world replication. Do not deploy or advertise this protocol as implemented until code, integration tests, and load tests exist.
