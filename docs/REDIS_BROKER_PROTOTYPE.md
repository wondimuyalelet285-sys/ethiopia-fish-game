# Redis broker adapter prototype

## Status

`redis_world_broker.py` is an async adapter around an injected Redis client. It validates the existing versioned event envelope, routes events to a channel derived from the world ID, and closes subscriptions on exit. It is not connected to FastAPI, the Telegram bot, PostgreSQL, or Render.

## Redis Pub/Sub delivery semantics

Redis Pub/Sub is at-most-once: messages published while a gateway is disconnected are lost. The adapter is therefore suitable only as a first staging transport when clients can resnapshot after reconnect or a sequence gap. It is not a durable event log.

For crash-safe publication, add a transactional PostgreSQL outbox written in the same transaction as each world sequence change, then have a worker publish/retry outbox rows. If replay is required, evaluate Redis Streams or another durable broker with consumer offsets. Do not claim delivery guarantees from Pub/Sub.

## Integration contract

- Create one shared Redis client per gateway process using deployment-managed credentials and TLS where supported.
- Authenticate the Telegram Web App `initData` before opening a world subscription; never accept a client-supplied Telegram user ID as identity.
- Subscribe only to an authorized world and send an authoritative PostgreSQL snapshot on connection.
- Publish only events whose database transaction has committed.
- Validate every received envelope, check the world ID, and apply only the next expected sequence.
- On reconnect, broker outage, or sequence gap, resnapshot before resuming incremental updates.
- Use bounded local queues and disconnect slow WebSocket clients.
- Set connection, socket, command, and health-check timeouts; never expose Redis credentials to the browser.

## Validation

The unit tests use a fake async Redis client to verify channel routing, event validation, cross-world rejection, subscription cleanup, and message handling. They do not prove Redis server behavior, multi-instance delivery, or load capacity.

## Dependencies and deployment

Install `redis==5.2.1` only in a dedicated staging environment when testing the adapter. The production `requirements.txt`, live Render service, and database are intentionally unchanged.
