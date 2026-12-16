# Staging environment preflight

Run the role-specific check in the isolated staging environment immediately
before starting that process. An explicit role is mandatory:

```sh
python staging_preflight.py --role web
python staging_preflight.py --role world-tick
python staging_preflight.py --role outbox-worker
python staging_preflight.py --role shot-command
```

Each process must receive only its own credentials:

| Role | Required settings |
| --- | --- |
| Web gateway | `FISH_GAME_ENV=staging`, `WEB_DATABASE_URL=postgresql://...?sslmode=require`, `WEB_REDIS_URL=rediss://dedicated-user:...@host:port/0`, `TELEGRAM_BOT_TOKEN`, `STAGING_PUBLIC_ORIGIN=https://your-staging-host.example`, `ALLOWED_ORIGINS` |
| World tick | `FISH_GAME_ENV=staging`, `WORLD_TICK_DATABASE_URL=postgresql://...?sslmode=require` |
| Outbox worker | `FISH_GAME_ENV=staging`, `OUTBOX_WORKER_DATABASE_URL=postgresql://...?sslmode=require`, `OUTBOX_WORKER_REDIS_URL=rediss://dedicated-user:...@host:port/0` |
| Shot command | `FISH_GAME_ENV=staging`, `SHOT_COMMAND_DATABASE_URL=postgresql://...?sslmode=require`, `TELEGRAM_BOT_TOKEN`, `STAGING_PUBLIC_ORIGIN=https://your-staging-host.example`, `ALLOWED_ORIGINS` |

Use PostgreSQL `sslmode=require`, `verify-ca`, or `verify-full`.
Redis URLs must use `rediss://`, a dedicated non-default ACL username, and a
password. The shot-command API does not use Redis. The world-tick worker does
not use Redis or Telegram credentials. Private workers must not receive the
bot token or frontend-origin settings.

Do not set generic `DATABASE_URL` or `REDIS_URL`; the launcher rejects
shared credentials and credentials belonging to another role. The
`STAGING_PUBLIC_ORIGIN` must be a bare HTTPS origin (no path), and
`ALLOWED_ORIGINS` must contain exactly that same origin. The live host
`ethiopia-fish-game.onrender.com` is explicitly rejected as a staging origin.

The preflight performs local configuration checks only. It does not connect to
PostgreSQL, Redis, Telegram, or the public internet. It does not print secret
values. A pass is necessary but not sufficient for deployment readiness:
database migrations, actual database grants, Redis ACL smoke tests, Telegram
initData verification, world seeding, backup/restore, worker supervision,
health checks, and end-to-end smoke tests remain separate gates.

Never run load tests against the live service. Keep staging credentials and
Telegram test-account data separate from production and out of Git and CI logs.
