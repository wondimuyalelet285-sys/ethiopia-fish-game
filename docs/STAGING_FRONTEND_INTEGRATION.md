# Staging frontend integration and hosting guide

This guide connects the standalone arcade browser client to the isolated
staging APIs. It does not wire the frontend into `index.html`, change the live
Render app, provision infrastructure, or authorize a production cutover.

## 1. Important architecture finding

The current staging backend launcher does not serve static frontend files.
The WebSocket gateway exposes the realtime API, and the shot-command process
exposes the shot API. The standalone `staging-fish-arcade.html` imports
`staging_fish_arcade.js`, which in turn imports `realtime_client.js` and
`shot_command_client.js`.

Therefore host the frontend as a separate static HTTPS site (or use another
reviewed static host) in the same isolated staging environment. Treat this as
an additional public-facing component, not as one of the four backend process
roles. Do not assume the API gateway automatically serves this HTML or its
JavaScript modules.

## 2. Required staging origins and endpoints

Before deploying the static site, reserve these exact values:

- `STAGING_FRONTEND_ORIGIN`: the static site's HTTPS origin, with no path,
  query, or trailing application route.
- `STAGING_GATEWAY_WSS_URL`: the gateway's secure WebSocket URL ending in
  `/ws/world`.
- `STAGING_SHOT_API_URL`: the shot service's HTTPS URL ending in
  `/api/shoot`.

Set the backend `STAGING_PUBLIC_ORIGIN` and `ALLOWED_ORIGINS` to the exact
frontend origin. Configure the WebSocket gateway's allowed origins to that
same origin. The shot API validates the browser Origin header and CORS against
the same origin. Do not use wildcard CORS, multiple unreviewed origins, HTTP,
or the live Render origin.

The WebSocket URL must use `wss://`; the shot API URL must use `https://`.
Never put a bot token, database URL, Redis URL, or any server secret in the
static site's environment variables or bundled assets.

## 3. Configure the HTML placeholders

In the staging copy of `staging-fish-arcade.html`, replace only the two
placeholder data attributes on the hidden `#staging-config` element:

- `data-shot-endpoint`: exact `STAGING_SHOT_API_URL`
- `data-world-socket`: exact `STAGING_GATEWAY_WSS_URL`

Do not change the live production `index.html`. The packaging script publishes
the staging page as `index.html` inside the separate staging output folder.
Do not copy staging endpoints into the production site. Keep the staging page
and its imported ES modules together so relative module imports resolve.

The page obtains identity only from Telegram Web App `initData` at runtime.
It must not read `initDataUnsafe`, accept a user ID from query parameters, or
store Telegram identity or credentials in local storage.

## 4. Build a clean static-site package

Use the standard-library packaging script from the repository root. Configure
only the three public staging URLs in the static host's build environment:

- `STAGING_FRONTEND_ORIGIN`: the static site's bare HTTPS origin.
- `STAGING_SHOT_API_URL`: the HTTPS shot endpoint ending in `/api/shoot`.
- `STAGING_GATEWAY_WSS_URL`: the WSS gateway endpoint ending in `/ws/world`.

Run:

```bash
python scripts/build_staging_frontend.py --output dist/staging-frontend
```

The script validates TLS, exact endpoint paths, rejects the live Render host
(including trailing-dot hostname forms), and injects only these public URLs.
It copies a strict four-file browser allowlist into the output folder and
renames the staging HTML entry point to `index.html`, which static hosts serve
by default. It does not accept bot tokens, database URLs, Redis URLs, or any
server credentials. Publish the contents of `dist/staging-frontend` as a
separate static site.
Do not publish the repository root.

## 5. Static-site deployment contents

Publish the following reviewed files together, preserving their relative paths:

- `index.html` (generated from the reviewed `staging-fish-arcade.html`);
- `staging_fish_arcade.js`;
- `realtime_client.js`;
- `shot_command_client.js`.

Include only browser-required assets. Do not publish Python modules, tests,
migration files, secret files, database dumps, or provider configuration
containing credentials. Ensure the static host serves JavaScript modules with
a JavaScript MIME type and does not cache personalized API responses.

## 6. Browser and Telegram checks

- [ ] Open the static HTTPS page from the dedicated staging Telegram bot's
      Mini App button/menu; do not use a production bot or live URL.
- [ ] Confirm Telegram Web App SDK is available and `initData` is non-empty.
- [ ] Confirm the browser requests the exact HTTPS shot endpoint and WSS
      gateway endpoint configured above.
- [ ] Confirm no request contains `initDataUnsafe`, a browser-supplied player
      ID, balance, reward, fish ID, or hit result.
- [ ] Confirm browser Origin exactly matches the configured backend origin.
- [ ] Confirm the shot API CORS preflight allows only the required POST method
      and headers for that one origin.
- [ ] Confirm the WebSocket handshake is accepted only for that origin and
      valid Telegram initData.
- [ ] Confirm two separate Telegram test accounts see the same authoritative
      world snapshot and events.
- [ ] Confirm the UI displays virtual coins only and makes no cash-value,
      deposit, or withdrawal claims.
- [ ] Inspect built assets and browser devtools to ensure no server secret is
      present. Redact initData before saving diagnostic screenshots/logs.

If the static host's default hostname changes, update the exact origin in all
backend settings and rerun the origin/CORS/WebSocket tests before opening the
Mini App.

## 7. Release boundary

The static frontend must remain a staging-only deployment. Do not import its
modules into the live `index.html`, change the live Render service, merge
PR #27, or migrate production data as part of this guide. A production cutover
requires a separate explicit approval after all staging security, data
integrity, recovery, and performance gates pass.

## Current status

This is an operator guide only. No static site, API host, DNS name, Telegram
Mini App button, or cloud resource has been provisioned by this document.
Frontend-to-backend end-to-end behavior remains untested against real staging
services.
