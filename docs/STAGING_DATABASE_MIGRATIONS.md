# Staging PostgreSQL migrations

This procedure is for the isolated Render staging database only. It must never be pointed at the live service database.

## Safety gates

- The runner defaults to **dry-run**. It does not execute migration SQL unless `--apply` is passed.
- It requires `FISH_GAME_ENV=staging`.
- It accepts only `FISH_STAGING_DATABASE_URL`, never the generic `DATABASE_URL`.
- It checks the exact database name `ethiopia_fish_game_staging_db`, a Render PostgreSQL hostname, and TLS.
- It takes a PostgreSQL advisory lock to prevent two migration processes from running together.
- It stores each applied filename and SHA-256 checksum in `public.schema_migrations`. A changed already-applied file or unknown history record stops the runner.
- Each migration's SQL and its history row are committed in one transaction.

## Before running

1. Confirm the target in Render is the staging database, not the live service.
2. Take a backup/snapshot if the Render plan supports it.
3. Ensure the staging database is in the expected empty state. If it contains application tables but has no migration history, the runner intentionally refuses to proceed.
4. Keep the database URL in a secure environment variable or secret manager. Never commit it or paste it into chat.

## Run a dry-run

Install the pinned one-off dependency:

```bash
python -m pip install -r scripts/requirements-migrations.txt
```

Set the two environment variables in the shell or secure job environment:

```bash
FISH_GAME_ENV=staging
FISH_STAGING_DATABASE_URL=<private-secret-from-render>
```

Then run:

```bash
python scripts/apply_staging_migrations.py
```

Review the printed database name, hostname, applied count, and pending migration list. The command above is dry-run only.

## Apply

Only after the target and backup have been independently checked and the operator has explicitly approved the database change:

```bash
python scripts/apply_staging_migrations.py --apply
```

The runner applies migrations in numeric filename order (001–015). It prints one `APPLIED` line per successful migration. If it stops, do not delete `schema_migrations` or manually rerun SQL; inspect the database and migration history first.

## Seed the initial shared world

After all 15 migrations have been applied and reviewed, use the separate
idempotent seed utility to create the shared world row and four initial arcade
entities. It uses the same exact staging database-name, Render-host, TLS, and
`FISH_GAME_ENV=staging` safety checks as the migration runner. It uses
`FISH_STAGING_DATABASE_URL` (migration/operator credential), not a runtime
service login.

Preview first:

```bash
python scripts/seed_staging_world.py
```

The default is dry-run. It reports whether the world is absent or already
exists and does not change rows. Only after confirming the target database and
backup, explicitly approve the seed operation with:

```bash
python scripts/seed_staging_world.py --apply
```

The seed is idempotent: if the shared world already exists, it leaves its fish
population untouched. It does not reset balances, delete entities, or modify
the live SQLite/Render service. Do not run it against production.

## Important limits

This script does not create Render services, set secrets, seed the game world, configure Telegram, or deploy the staging web app. A successful migration run is only one prerequisite for the separate staging integration test. It does not modify the live SQLite database or live Render service.
