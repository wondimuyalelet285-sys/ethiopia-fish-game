# Dedicated PostgreSQL outbox worker (prototype)

## Purpose

`PostgresOutboxWorker` repeatedly invokes `PostgresOutboxDispatcher.dispatch_once()`
until its supplied `asyncio.Event` is set. It is intended for a dedicated worker
process, separate from FastAPI request handlers and WebSocket gateway processes.

## Wiring

Construct a PostgreSQL connection factory, an async Redis client, a
`RedisWorldBroker`, a `PostgresOutboxDispatcher(connect, broker.publish)`, and
then `PostgresOutboxWorker(dispatcher)`. On process shutdown, set the stop
event and await the worker task before closing Redis and other resources.

The worker does not create clients, load secrets, apply migrations, or start
itself. Those are deployment responsibilities and must be configured explicitly.
Do not run it inside every web worker: multiple dedicated worker processes are
supported by PostgreSQL row leases and per-world ordering in the dispatcher.

## Polling and failure behavior

- Default idle polling interval is 250 ms.
- Infrastructure errors use exponential process-level backoff from 2 seconds
  up to 30 seconds; exception messages are not logged because they may contain
  credentials or internal connection details.
- The dispatcher's own event retry policy remains authoritative for individual
  event failures.
- Shutdown is cooperative and checked between dispatch cycles and waits. A
  currently executing database or Redis operation must still have its own
  bounded timeout in the configured client/connection.

## Status and limitations

This is an independently testable prototype. It is not wired into `main.py`,
a process supervisor, Render, or production PostgreSQL/Redis. No production
secrets or infrastructure are configured. CI tests worker lifecycle behavior;
end-to-end deployment and load tests remain outstanding.
