# Staging fish arcade frontend

## What this adds

`staging-fish-arcade.html` is a separate staging-only game page. It does not
replace or import into the live `index.html`. Its module:

- Opens the authenticated shared-world WebSocket using fresh Telegram
  `initData` for each connection/reconnect.
- Renders only entities from the authoritative PostgreSQL snapshot. The staging renderer recognizes fish, golden_fish, shark, scorpion, and bomb; unknown types are rejected.
- Applies the ordered movement and shot-resolution events from the realtime
  protocol; a sequence gap is handled by the realtime client's resnapshot flow.
- Sends shots through the separate HTTPS shot-command API. The browser sends
  normalized coordinates and a 1–50 virtual-coin amount, never a player ID,
  balance, hit result, or fish ID.
- Displays the persisted server response rather than inventing a local reward.
- Draws a rotating cannon aimed at the latest tap and a short-lived cosmetic projectile tracer. This animation is presentation-only; hit detection, rewards, and balance remain server-authoritative.
- Adds gentle per-fish swim bobbing and rotates each fish along its server velocity. Fish retain one continuous position as they cross the visible boundary; they are not mirrored to the opposite edge. The canvas clips them naturally while the server removes them after they leave the off-screen margin. It also adds a gold glow and reward badge for golden fish, plus a subtle warning ring for hazards. These are cosmetic only and do not move authoritative hitboxes.

## Staging configuration

Before serving this page, replace the two host placeholders in the page's
`#staging-config` element with the separately provisioned staging origins:

- `data-shot-endpoint`: HTTPS URL ending in `/api/shoot`.
- `data-world-socket`: WSS URL ending in `/ws/world`.

The server-side exact allowed Origin must match the page's HTTPS origin. The
bot token must remain in the server environment and must never be placed in
HTML or JavaScript. Do not configure these values with the live Render host.

## Current prototype boundaries

Migration 005 adds an authoritative `entity_type` to `world_fish` with
the allowed values `fish`, `golden_fish`, `shark`, `scorpion`, and `bomb`.
World snapshots and shot results now carry this server-defined type, and the
staging renderer displays the matching visual. Existing rows default to
ordinary fish. Database constraints reject coin rewards for hazards
(`shark`, `scorpion`, and `bomb`).

Hazard collision consequences (damage, life loss, temporary weapon disable,
etc.), cannon upgrades, bosses, spawn schedules, and golden-fish reward tuning
are not implemented yet. A hazard hit currently consumes the entity and charges
the normal shot cost without awarding coins. These rules need explicit design
and server-side tests before they are activated.

The page currently has no real staging hostname, credentials, database, Redis,
or deployed gateway/API. It is not a playable public URL until those are
provisioned and end-to-end tested. The 100,000 concurrent-player goal remains
unproven and requires separate measured load testing.

All balances and rewards in this prototype are virtual coins with no cash
value. No deposits, withdrawals, or real-money gameplay are implemented.
