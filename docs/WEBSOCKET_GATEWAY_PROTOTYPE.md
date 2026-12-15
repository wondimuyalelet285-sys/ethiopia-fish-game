# Authenticated WebSocket gateway prototype

## Status

`realtime_gateway.py` registers an optional `/ws/world` endpoint when explicitly installed by an application. It is not imported by `main.py`, not connected to Render, and not a production deployment.

## Connection sequence

1. Reject requests whose Origin is not in the explicitly configured HTTPS allowlist.
2. Apply a per-process connection semaphore.
3. Accept the socket and require the first frame to be a small JSON authentication message containing Telegram Web App `initData`.
4. Call the injected Telegram verifier. The existing `main.py:verify_init_data` verifies the HMAC and one-hour freshness window; the bot token stays server-side.
5. Check the authenticated Telegram numeric user ID against the injected ban lookup.
6. Start the world-scoped Redis subscription and wait until subscription setup completes.
7. Send an authoritative PostgreSQL snapshot. Events received during snapshot generation are buffered.
8. Forward only contiguous world sequences. Ignore stale/duplicate events; if a sequence gap occurs, send a fresh snapshot because Redis Pub/Sub is at-most-once.
9. Accept only small ping frames from clients. Shooting, rewards, balances, and fish ownership remain server-authoritative and must not be accepted as client WebSocket commands.

## Operational controls and limitations

- Explicit HTTPS Origin allowlist; no wildcard.
- Five-second authentication and send deadlines.
- Bounded per-connection event queue and bounded process connection count.
- Slow consumers are disconnected; they must reconnect and receive a snapshot.
- Redis Pub/Sub can lose messages. The gateway resnapshots on observed sequence gaps, but a transactional outbox or replayable stream is still required for crash-safe event delivery.
- The gateway uses dependency injection for snapshot loading and ban lookup; production must use a shared PostgreSQL pool and efficient account/ban lookup.
- Multi-process deployment requires every gateway to subscribe to the same broker and share the same authoritative database.
- No claim of 100,000 concurrent users. Capacity must be established with staged load tests across multiple gateway instances.
- No changes to live Render, production requirements, or the existing virtual-coin demo.
