# Isolated shot-command API

## Scope

This API is a separate staging process. It is not mounted into the live FastAPI
app, does not change `main.py` or `index.html`, and does not enable the current
Render demo. It handles virtual-coin shots only.

Run it with:

```sh
python staging_launcher.py --role shot-command
```

The process receives only `SHOT_COMMAND_DATABASE_URL`, the staging Telegram
bot token, and the exact staging frontend origin settings. It does not receive
Redis credentials. The database login must be a member of the
`fish_shot_runtime` group role created by migration 004.

## Request contract

Send HTTPS POST requests to the staging host's `/api/shoot` endpoint:

- Header `X-Telegram-Init-Data`: the current raw
  `Telegram.WebApp.initData` string. Do not send `initDataUnsafe`, a Telegram
  user ID, or a cached identity object.
- Header `Origin`: automatically supplied by the browser and must exactly
  match `STAGING_PUBLIC_ORIGIN`.
- Content-Type: `application/json`.

Example JSON body:

```json
{
  "command_id": "a fresh UUID for this shot",
  "x": 0.42,
  "y": 0.61,
  "amount": 5
}
```

Coordinates are normalized to the 0–1 game-world range. Shot amount must be an
integer from 1 to 50 virtual coins. Unknown fields are rejected. The browser
must not send a player ID, balance, reward, hit result, or fish ID.

The server verifies Telegram's HMAC signature and `auth_date` (maximum age
one hour for this endpoint). It derives the player ID only from that verified
payload, then performs the transactional shot operation in PostgreSQL. The
database transaction is authoritative for balance, fish collision/consumption,
ledger entries, replay protection, world sequence, and outbox event creation.
The same `command_id` is idempotent for the same Telegram player. The browser helper retries one ambiguous transport failure, timeout, rate-limit response, or server error using the exact same command ID and shot payload (while refreshing Telegram initData). This lets PostgreSQL replay the original stored result if the first request committed but its response was lost; it does not create a second charge. A new intentional shot always receives a new command ID.

## Responses and failure behavior

Successful requests return the persisted shot result. Expected HTTP errors:

- 401: missing, invalid, or expired Telegram initData.
- 403: request Origin is not the configured staging origin.
- 422: invalid body or shot parameters.
- 429: the bounded in-flight request limit is full.
- 503: database/shot service is unavailable.

The service does not expose database exception text or credentials. PostgreSQL
statement and lock timeouts are configured by the staging pool. The outbox
worker publishes committed `shot_resolved` events to Redis; the WebSocket
gateway distributes the authoritative world update to connected players.

## Browser integration example

The staging-only `shot_command_client.js` helper validates shot values, asks
Telegram for fresh `initData` on every shot, generates a unique command UUID,
and sends only the fields in the request contract. It never sends a player ID
or caches Telegram identity data.

```js
import { createShotCommandClient } from "./shot_command_client.js";

const tg = window.Telegram?.WebApp;
const shotClient = createShotCommandClient({
  endpoint: "https://SHOT_API_STAGING_HOST/api/shoot",
  getInitData: () => tg?.initData ?? "",
});

// Call when the player taps the game field.
const result = await shotClient.fire({ x: 0.42, y: 0.61, amount: 5 });
```

Replace the placeholder host only with the operator-provisioned HTTPS staging
API hostname. Never embed the bot token in browser code. Do not import this
module into the live `index.html`; first test it with the separate staging
service, database role, Telegram auth, CORS, replay protection, and multiplayer
event flow.

## Deployment blockers

This code does not provision a hosting service, database, login role, bot,
domain, TLS certificate, or rate limit policy. The operator must provision
those in a separate staging environment, apply migrations 001–004, verify the
actual `fish_shot_runtime` login's effective grants, and test HTTPS Origin and
Telegram initData behavior. Do not use production credentials or data.

No deposits, withdrawals, cash-value rewards, or real-money gameplay are
implemented. The 100,000-player capacity target is not established by unit or
CI tests; it requires separately provisioned infrastructure and measured load
testing.
