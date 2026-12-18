# Dedicated staging process launcher

The launcher is deliberately separate from `main.py` and the live Render
application. It refuses to start unless the full staging preflight passes.

## Role-specific secret/environment settings

Configure secrets only in the isolated staging provider's secret manager.
Each service receives only the credentials its role actually needs:

| Process | PostgreSQL setting | Redis ACL setting |
| --- | --- | --- |
| Web gateway | `WEB_DATABASE_URL` | `WEB_REDIS_URL` |
| Authoritative world tick | `WORLD_TICK_DATABASE_URL` | Not required |
| Transactional outbox publisher | `OUTBOX_WORKER_DATABASE_URL` | `OUTBOX_WORKER_REDIS_URL` |
| Shot command API | `SHOT_COMMAND_DATABASE_URL` | Not required |

Every database URL must use PostgreSQL with `sslmode=require` or stronger.
Every Redis URL must use `rediss://username:password@host:port/db` with a
dedicated, non-default Redis ACL username and password. The shot-command API
uses PostgreSQL only and must not receive any Redis credential. Do not set generic
`DATABASE_URL` or `REDIS_URL`; the launcher rejects them. It also rejects
credentials belonging to another process role.

Every process needs `FISH_GAME_ENV=staging` and its role-specific database/Redis credentials. Only the public web gateway and shot-command API need the following client-facing settings:

- `TELEGRAM_BOT_TOKEN`: staging bot token; never expose it to the browser
- `STAGING_PUBLIC_ORIGIN`: exact HTTPS staging frontend origin
- `ALLOWED_ORIGINS`: exactly the same single origin

Private world-tick and outbox workers must not receive the Telegram bot token or frontend-origin settings. `PORT` is optional for every service and defaults to 8000.

Do not paste secret values into GitHub, issues, chat, source code, or logs.
The launcher prints only the selected role and non-secret preflight checks.

## Redis ACL policy

The broker uses Redis Pub/Sub only. All ACL users must start from a deny-all
baseline, have no key permissions, and be restricted to the channel pattern
`&ethiopia-fish:world:*`. Use separate users and the minimum command sets:

- Web gateway: `+ping +client|setinfo +subscribe +unsubscribe`
- World tick: no Redis credential or connection (it writes state and events
  to PostgreSQL; the outbox worker publishes to Redis)
- Outbox worker: `+ping +client|setinfo +publish`

The Web gateway must not publish; the Outbox worker must not subscribe. The
World Tick has no Redis connection at all. Deny all key reads and writes.
Do not grant broad categories such as `+@all`, `+@pubsub`, or key access.
Redis versions differ in support for `CLIENT SETINFO`; verify the exact
server version and redis-py 5.2.1 behavior in an isolated integration test.
If the client requires another command, add only that exact subcommand after
review. Never share the default ACL user or a credential between roles.

Example ACL setup (replace the placeholder passwords in the provider's
secret manager; do not put real passwords in shell history):

```text
ACL SETUSER web_user reset on >WEB_SECRET resetchannels &ethiopia-fish:world:* -@all +ping +client|setinfo +subscribe +unsubscribe
ACL SETUSER tick_user reset on >TICK_SECRET resetchannels &ethiopia-fish:world:* -@all +ping +client|setinfo
ACL SETUSER outbox_user reset on >OUTBOX_SECRET resetchannels &ethiopia-fish:world:* -@all +ping +client|setinfo +publish
```

These commands are a policy template, not an executed configuration. Test
allowed and denied operations with each user: Web subscribe succeeds/publish
fails; Tick ping succeeds/subscribe and publish fail; Outbox publish succeeds/
subscribe fails; key GET/SET fail for all. Also verify the channel pattern
restricts publish/subscribe to the intended world namespace. Do not deploy
until these tests pass on the actual staging Redis service.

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
`fish_shot_runtime`, apply migrations 001–014 in numerical order in staging; migration 008 grants the shot-command role only the account-provisioning INSERT permissions it needs, while migrations 009–014 define and constrain the creature reward profiles,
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
database roles or Redis ACL users, seed the shared world, or deploy itself.
Before first startup, an operator must review and apply migrations 001–014 in
numerical order to the dedicated staging database, create least-privilege database login roles
and Redis ACL users, make the shot-command login a member of
`fish_shot_runtime`, seed the initial world row and fish, and verify backup/restore.
Use staging-only bot token and infrastructure. Do not point it at the live
Render service or production data.

This launcher is not deployed. The app is not connected to `index.html` or
the live Mini App. No deposits, withdrawals, cash-value rewards, or real-money
game behavior is enabled. A successful CI run is not a deployment or a load
test. The 100,000-player capacity target remains unproven.


## Redis ACL smoke test

After creating the two ACL users on the isolated staging Redis service, run
the manual integration check from a controlled operator environment that can
reach that staging endpoint:

```sh
RUN_REDIS_ACL_SMOKE=1 python tests/redis_acl_smoke.py
```

For this one-off check only, provide the `WEB_REDIS_URL` and
`OUTBOX_WORKER_REDIS_URL` values to the test
process through the operator's secret manager. Do not use this combined
environment for any deployed application role: the launcher deliberately
rejects credentials belonging to other roles. The smoke test verifies PING,
each role's allowed/denied Pub/Sub operations, and denied key GET/SET. It
prints pass/fail labels only and never prints credential values. It requires
a dedicated staging Redis database and must never be pointed at production.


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
