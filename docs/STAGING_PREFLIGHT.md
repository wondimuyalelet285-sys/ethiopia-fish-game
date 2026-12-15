# Staging environment preflight

Run this check in the isolated staging environment immediately before starting the app or load tests:

```sh
python staging_preflight.py
```

Required environment variables:

- `FISH_GAME_ENV=staging`
- `DATABASE_URL=postgresql://...?...sslmode=require` (or `verify-ca` / `verify-full`)
- `REDIS_URL=rediss://...` (TLS required)
- `TELEGRAM_BOT_TOKEN` (secret; never commit it)
- `STAGING_PUBLIC_ORIGIN=https://your-staging-host.example` (bare origin, no path)
- `ALLOWED_ORIGINS` must contain exactly the same staging origin

The preflight performs local configuration checks only. It does not connect to PostgreSQL, Redis, Telegram, or the public internet. It does not print secret values. A pass is necessary but not sufficient for deployment readiness: database migrations, Telegram initData verification, ban lookup, snapshot loading, worker supervision, health checks, and end-to-end smoke tests remain separate gates.

The live host `ethiopia-fish-game.onrender.com` is explicitly rejected as a staging origin. Never run load tests against the live service. Keep staging credentials separate from production credentials and do not expose them in CI logs.