# Realtime Gateway Integration Plan

## Status

This document describes the next integration step after the versioned event protocol and the in-process `WorldFanout` prototype. It is a design plan, not a deployed gateway. The current Render service remains unchanged and continues to use the existing virtual-coin demo.

## Target request flow

1. A Telegram Mini App sends its Telegram Web App `initData` to the backend over HTTPS.
2. The backend validates the signature and freshness of `initData` on the server. Never trust a user ID supplied separately by the browser.
3. The authenticated connection requests a world snapshot. The snapshot contains the world ID, authoritative sequence number, and current fish state.
4. The gateway subscribes the connection to the requested world only after authorization.
5. The simulation commits a state change and its monotonically increasing world sequence in PostgreSQL.
6. The committed event is published through a durable broker (Redis Pub/Sub is a possible first adapter; Redis Streams or another durable transport should be evaluated if replay is required).
7. Each gateway instance validates the event envelope and fans it out only to local connections subscribed to that world.
8. The client applies only the next expected sequence. A duplicate/old event is ignored; a sequence gap triggers a fresh snapshot rather than guessing missing state.

## Required components

- **HTTP/WebSocket gateway:** connection lifecycle, heartbeat, origin checks, message-size limits, per-connection send deadlines, and graceful shutdown.
- **Telegram authentication:** validate raw `initData` using the bot token on the server; reject expired/future-dated data according to a documented clock-skew policy. Do not put the bot token in frontend code or log raw init data.
- **World service:** PostgreSQL remains authoritative for balances, fish ownership/hits, and world sequence. WebSocket messages must never decide rewards or balances.
- **Broker adapter:** publish only after the database transaction commits. Include world ID and committed sequence in every event. Broker delivery is not proof that a database transaction succeeded.
- **Local fan-out:** bounded queues per connection; evict slow consumers and let them reconnect/resnapshot. Never let one slow socket block simulation or other players.
- **Resynchronization:** snapshot on connect/reconnect and whenever a sequence gap is observed. Snapshot sequence must be at least as new as the last applied event.
- **Observability:** active connections by gateway/world, publish-to-send latency, queue depth, dropped/evicted connections, sequence gaps, snapshot rate, broker lag, database pool saturation, and error rates.

## Ordering and failure handling

- The database transaction is the source of truth for ordering; use the committed world sequence.
- Publish after commit. If the process crashes between commit and publish, an outbox table/worker or a replayable broker is required to guarantee eventual publication.
- Consumers must tolerate duplicate delivery and reject stale sequence numbers.
- Do not assume global ordering across different worlds. Ordering is required within each world.
- On broker disconnect, stop claiming realtime freshness; reconnect the broker and resnapshot or replay before resuming event delivery.
- On client backpressure, disconnect the slow client and require a fresh snapshot on reconnect.

## Scaling path

1. Complete the gateway and broker adapter with integration tests.
2. Add an outbox or durable event publication mechanism and test crash/retry cases.
3. Run a small staging deployment with multiple gateway processes and verify cross-instance delivery and resynchronization.
4. Load-test progressively (for example 100, 1,000, 10,000 connections) while measuring CPU, memory, network, broker, and database saturation.
5. Only estimate 100,000 concurrent connections after measured tests, capacity modelling, and a documented deployment topology. A single free Render instance is not an appropriate target for this scale.

## Explicit non-goals

- No production deployment or database migration in this prototype.
- No real-money deposits, withdrawals, cash prizes, or paid entry. Keep the game virtual-coins-only until the required legal and payment approvals exist.
- No claim that the current prototype supports 100,000 concurrent users or a production-ready shared world.
