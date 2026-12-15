# Dedicated staging process launcher

The launcher is deliberately separate from `main.py` and the live Render
application. It refuses to start unless the full staging preflight passes.

## Required secret/environment settings

Configure these only in the isolated staging provider's secret manager:

- `FISH_GAME_ENV=staging`
- `DATABASE_URL`: dedicated PostgreSQL URL with `sslmode=require` or stronger
- `REDIS_URL`: dedicated TLS Redis URL beginning with `rediss://`
- `TELEGRAM_BOT_TOKEN`: staging bot token; never expose it to the browser
- `STAGING_PUBLIC_ORIGIN`: exact HTTPS staging frontend origin
- `ALLOWED_ORIGINS`: exactly the same single origin
- `PORT`: optional service port, default 8000

Do not paste secret values into GitHub, issues, chat, source code, or logs.
The launcher prints only the selected role and non-secret preflight checks.

## Run exactly one role per service

Install `requirements-staging.txt`, then configure three separately managed
staging processes using the same isolated staging secrets:

- Web gateway: `python staging_launcher.py --role web`
- Authoritative world tick: `python staging_launcher.py --role world-tick`
- Transactional outbox publisher: `python staging_launcher.py --role outbox-worker`

Only the world-tick process enables `run_world_tick`; only the outbox process
enables `run_outbox_worker`. The web gateway enables neither. Do not run two
world-tick processes: this prototype has no distributed leader election.
The two worker services must be private/internal services with no public
traffic. Only the web gateway should receive public HTTPS/WebSocket traffic.
If the hosting provider cannot isolate worker services, do not deploy this
launcher there until an appropriate process supervisor/worker design exists.

The current implementation starts a FastAPI app in each role so the runtime
lifespan can own resource startup/shutdown. Worker-role services must therefore
be configured as private and must not be advertised as public API endpoints.

## What this does not do

The launcher does not provision cloud resources, apply SQL migrations, create
database roles, seed the shared world, or deploy itself. Before first startup,
an operator must review and apply migrations 001 and 002 to the dedicated
staging database, create least-privilege database roles, seed the initial
world row and fish, and verify backup/restore. Use staging-only bot token and
infrastructure. Do not point it at the live Render service or production data.

This launcher is not deployed. The app is not connected to `index.html` or the live Mini App. No deposits,
withdrawals, cash-value rewards, or real-money game behavior is enabled.
A successful CI run is not a deployment or a load test. The 100,000-player
capacity target remains unproven.
