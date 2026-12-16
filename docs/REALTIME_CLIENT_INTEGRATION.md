# Realtime browser client integration

## Status

`realtime_client.js` is a staging-only client module. It is not imported by
`index.html`, is not part of the live Render application, and does not enable
multiplayer on the current virtual-coin demo.

## Contract

The module expects the versioned envelope emitted by `realtime_protocol.py`:

- Initial and recovery messages use `type: "snapshot"`.
- Incremental messages use `type: "fish_moved"`, `"fish_removed"`,
  `"fish_spawned"`, or `"shot_resolved"`.
- Every world message includes `v: 1`, `world_id`, `sequence`, and an object
  `payload`. The gateway decoder rejects duplicate object keys and non-standard
  JSON constants such as NaN and Infinity, in addition to enforcing the envelope
  shape and 64 KiB size limit.
- Heartbeat replies use `{"type":"pong"}`.

The client ignores duplicate/stale sequence numbers, applies only the next
sequence, and closes on a gap so that the bounded reconnect flow obtains a new
authoritative snapshot. The gateway also rejects any broker event whose
`world_id` differs from the world assigned to that WebSocket connection. Each reconnect calls `getInitData()` again; callers
must return the current Telegram Web App `initData`, not a cached value.

## Staging-only example

Bundle or serve `realtime_client.js` as an ES module from the isolated staging
frontend. Do not add this to the live `index.html` until staging has passed
authentication, reconnect, resynchronization, and cross-instance tests.

```js
import { connectFishWorld } from "./realtime_client.js";

const tg = window.Telegram?.WebApp;
const connection = connectFishWorld({
  url: "wss://STAGING_HOST/ws/world",
  getInitData: () => tg?.initData ?? "",
  onSnapshot: (snapshot) => {
    // Replace local fish state from snapshot.payload.fish.
    renderAuthoritativeWorld(snapshot.payload.fish);
  },
  onEvent: (event) => {
    // Apply the validated next-sequence event to the local renderer.
    applyWorldEvent(event);
  },
  onStatus: (status) => {
    showConnectionStatus(status.state);
  },
});

// Call connection.close() when the Mini App/game view is disposed.
```

Replace `STAGING_HOST` only with the separately provisioned HTTPS staging
hostname. The server must allow that exact browser Origin and validate Telegram
initData using a server-side bot token. Never put the bot token in this module.

## Required tests before frontend wiring

1. Fresh initData is requested for every reconnect.
2. A dropped socket reconnects with bounded exponential backoff and jitter.
3. A snapshot resets the applied sequence; duplicate and stale events are ignored.
4. A sequence gap triggers reconnect and a fresh snapshot.
5. Each supported event type is delivered to `onEvent`; unknown types are rejected.
6. Invalid auth does not create an unbounded retry loop.
7. Explicit `close()` cancels retry and heartbeat timers and prevents reconnect.
8. Two gateway instances deliver ordered events and resynchronize after broker loss.

No staging host, credentials, or live deployment are created by this client module.
