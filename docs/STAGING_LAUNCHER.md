# Dedicated staging process launcher

The launcher is deliberately separate from `main.py` and the live Render
application. It refuses to start unless the full staging preflight passes.

## Role-specific secret/environment settings

Configure secrets only in the isolated staging provider's secret manager.
Each service receives only the credentials its role actually needs:

| Process | PostgreSQL setting | Redis setting |
| --- | --- | --- |
| Web gateway | `WEB_DATABASE_URL` | `WEB_REDIS_URL` |
| Authoritative world tick | `WORLD_TICK_DATABASE_URL` | Not required |
| Transactional outbox publisher | `OUTBOX_WORKER_DATABASE_URL` | `OUTBOX_WORKER_REDIS_URL` |
| Shot command API | `SHOT_COMMAND_DATABASE_URL` | Not required |

Every database URL must use PostgreSQL with `sslmode=require` or stronger.
For the approved Render Free staging profile, both Redis settings point to the
same private internal Key Value URL in the same workspace and Oregon region:
`redis://red-<instance-id>:6379/0`. The URL has no username/password, TLS, or
per-role ACL support. Keep external access disabled and do not use an external
`rediss://` URL. The web and outbox processes still receive the URL only under
their own role-specific setting; the shot-command and world-tick processes
receive no Redis setting. Do not set generic `DATABASE_URL` or `REDIS_URL`.
The launcher rejects public Redis hosts and authenticated URLs in this profile.

Every process needs `FISH_GAME_ENV=staging` and its role-specific database/Redis credentials. Only the public web gateway and shot-command API need the following client-facing settings:

- `TELEGRAM_BOT_TOKEN`: staging bot token; never expose it to the browser
- `STAGING_PUBLIC_ORIGIN`: exact HTTPS staging frontend origin
- `ALLOWED_ORIGINS`: exactly the same single origin

Private world-tick and outbox workers must not receive the Telegram bot token or frontend-origin settings. `PORT` is optional for every service and defaults to 8000.

Do not paste secret values into GitHub, issues, chat, source code, or logs.
The launcher prints only the selected role and non-secret preflight checks.

## Render Free staging Redis security profile

Render Free Key Value is Valkey-compatible and is reachable from same-region
services over Render's private network. This staging profile deliberately uses
that private internal URL only. It does **not** provide TLS on the internal URL,
multiple ACL users, per-role Redis command/channel restrictions, or persistence.
The instance is therefore for disposable staging only, not production.

- Keep external access disabled; never add public IP allow-list entries.
- Do not put the Key Value endpoint on the public internet.
- Only the web gateway and outbox worker receive their own role-specific
  environment variable, although both point to the same internal instance.
- The world-tick and shot-command processes receive no Redis URL.
- The broker uses Pub/Sub only. Authoritative state and the transactional outbox
  remain in PostgreSQL; Redis is a transient notification channel. On Redis
  restart, clients must resynchronize from PostgreSQL snapshots/events.
- Configure `maxmemoryPolicy=noeviction` so the instance does not silently evict
  keys if future code adds any; this does not make Free Redis durable.
- Never reuse this profile for production or claim that it preserves events
  during a Redis restart.

This is a documented reduction from the original TLS + separate ACL-user
architecture, accepted only for isolated Free staging. A paid Redis-compatible
provider with TLS and independent ACL identities is required to restore the
original security boundary.

## One-service Free staging profile

A combined staging profile is now available for a **separate, disposable**
Render Free Web Service. It does not modify the existing live service. Configure
all of these settings on that staging service only:

- `FISH_GAME_ENV=staging`
- `WEB_DATABASE_URL`, `WORLD_TICK_DATABASE_URL`,
  `OUTBOX_WORKER_DATABASE_URL`, and `SHOT_COMMAND_DATABASE_URL`
  with four distinct PostgreSQL login credentials, each using TLS.
- `WEB_REDIS_URL` with the private internal Render Free Key Value URL.
- `TELEGRAM_BOT_TOKEN`, `STAGING_PUBLIC_ORIGIN`, and
  `ALLOWED_ORIGINS` containing exactly the staging HTTPS origin.

The combined preflight rejects duplicate role connection URLs, generic shared
`DATABASE_URL`/`REDIS_URL`, the live Render hostname, and Redis URLs
outside the private Render `red-*` network. The launcher constructs one
pool per PostgreSQL role and mounts the authenticated shot API into the gateway.
The world tick and outbox worker run as supervised tasks in the same process;
the advisory lock prevents a second world tick loop for the same world.

Use this start command only on the separate staging service:

`python staging_launcher.py --role combined`

This mode has one process and one service boundary, but it does **not** create
per-role Redis ACL isolation: Render Free Key Value has a shared unauthenticated
access boundary and no persistence. The profile is for disposable staging
only. Do not deploy it until CI passes, the database roles/migrations/world seed
are provisioned, and the owner explicitly approves a separate staging deploy.

## Run exactly one role per service

Install `requirements-staging.txt`, then configure four separately managed
staging processes:

- Web gateway: `python staging_launcher.py --role web`
- Authoritative world tick: `python staging_launcher.py --role world-tick`
- Transactional outbox publisher: `python staging_launcher.py --role outbox-worker`
- Shot command API: `python staging_launcher.py --role shot-command`

Migration 004 defines `fish_shot_runtime` for the shot-command service. The
isolated launcher now supports `python staging_launcher.py --role shot-command`
using only `SHOT_COMMAND_DATABASE_URL` and the staging bot token. This process
verifies Telegram Web App initData on every `POST /api/shoot`, derives the player
ID only from the verified Telegram payload, enforces the exact staging Origin,
and accepts only a command UUID, normalized coordinates, and a 1–50 virtual-coin
shot amount. The service is staging-only and is not connected to the live app.
The operator must provision a login role that is a member of
`fish_shot_runtime`, apply migrations 001–015 in numerical order in staging; migration 008 grants the shot-command role only the account-provisioning INSERT permissions it needs, while migrations 009–014 define and constrain the creature reward profiles, and migration 015 adds the world-tick entity lifecycle permissions,
and test the actual credential before startup. Migration 005 adds the arcade
entity types and prevents hazards from awarding coins; migration 006 adds the
fish lifecycle outbox event types and world-tick insert/delete privileges.

The standalone preflight command also requires an explicit role, for example
`python staging_preflight.py --role web`.

Only the world-tick process enables `run_world_tick`; only the outbox process
enables `run_outbox_worker`. The web gateway enables neither. The world-tick
runtime acquires a PostgreSQL session-level advisory lock scoped to its world
before starting the authoritative tick loop. A second world-tick process for
the same world fails closed while that lock is held; the lock is released on
shutdown or connection loss. This is a single-worker guard, not a substitute
for multi-region leader election or a failover orchestration system.
The world-tick and outbox services must be private/internal services with no
public traffic. The shot-command API accepts public HTTPS POST traffic from the
exact staging frontend origin only; it must be protected by TLS and provider
request limits. Only the web gateway receives WebSocket traffic.
If the hosting provider cannot isolate worker services, do not deploy this
launcher there until an appropriate process supervisor/worker design exists.

The current implementation starts a FastAPI app in each role so the runtime
lifespan can own resource startup/shutdown. Worker-role services must therefore
be configured as private and must not be advertised as public API endpoints.

## Database privilege requirements

Separate connection strings alone are not sufficient. Create distinct
PostgreSQL login roles and grant each only the table privileges documented in
`POSTGRES_MIGRATION_FOUNDATION.md`. Runtime roles must not be schema owners
or superusers. Keep the migration owner separate, verify effective grants,
and test that each role is denied access outside its intended table/operation
set before starting any staging process.

## What this does not do

The launcher does not provision cloud resources, apply SQL migrations, create
database roles or configure Key Value, seed the shared world, or deploy itself.
Before first startup, an operator must review and apply migrations 001–015 in
numerical order to the dedicated staging database, create least-privilege database login roles
and configure the private Render Free Key Value endpoint as described above, make the shot-command login a member of
`fish_shot_runtime`, seed the initial world row and fish, and verify backup/restore.
Use staging-only bot token and infrastructure. Do not point it at the live
Render service or production data.

This launcher is not deployed. The app is not connected to `index.html` or
the live Mini App. No deposits, withdrawals, cash-value rewards, or real-money
game behavior is enabled. A successful CI run is not a deployment or a load
test. The 100,000-player capacity target remains unproven.


## Redis ACL smoke test

The Redis ACL smoke test is not run against Render Free Key Value. Do not
attempt to create ACL users or test TLS there; the platform does not expose
those controls on the Free internal endpoint.

## Dedicated Telegram bot entry worker

The staging bot entry is a separate private long-polling process. Configure only
these environment values in that worker's secret manager:

- `FISH_GAME_ENV=staging`
- `TELEGRAM_BOT_TOKEN`: token from a separate staging Telegram bot created
  for testing; never reuse the live bot token
- `STAGING_PUBLIC_ORIGIN`: the exact non-live HTTPS staging origin
- `STAGING_WEBAPP_URL`: the HTTPS game page on that exact origin, for example
  `https://fish-staging.example.test/` (the staging frontend build publishes its game page as `index.html` at the site root)

Install `requirements-staging.txt`, then run
`python staging_telegram_bot_worker.py` as a private worker (not a public web
service). The worker uses Telegram long polling, registers only the staging
`/start` router, and does not set or replace a webhook. It rejects the live
Render hostname, non-HTTPS URLs, cross-origin game pages, and non-staging
environment configuration. Do not run two polling workers with the same
staging bot token simultaneously.

This entry worker only sends the Mini App launch button. The actual staging
web gateway, shot-command API, PostgreSQL, Redis, and world/outbox workers
must still be provisioned and configured independently before the button
opens a playable shared ocean. The bot worker is not deployed by CI and does
not change the live Telegram bot.
