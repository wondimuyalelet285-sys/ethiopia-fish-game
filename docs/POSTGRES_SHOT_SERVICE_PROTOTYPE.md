# PostgreSQL shot service prototype

## Status and safety boundary

This is an isolated backend prototype on its own branch. It is not imported by
`main.py`, is not enabled by Render, and does not change the live SQLite game.
No production database credentials are configured. Do not merge or deploy it as
a production cutover.

## What the prototype does

`postgres_shot_service.py` implements a synchronous psycopg-compatible service
that accepts a trusted player ID, UUID command ID, normalized aim coordinates,
and a virtual-coin amount. It:

- inserts a durable idempotency command before doing work;
- returns the stored response for a repeated player/command pair;
- locks the player's account and identity row, rejects banned players, and checks the available virtual-coin balance;
- resolves a hit from persisted fish coordinates and radius, never from a
  client-supplied hit or reward;
- locks and deletes a hit fish so competing transactions cannot both consume it;
- writes cost/reward ledger entries, updates the cached balance, advances the
  shared-world sequence, and stores the response in one transaction;
- stores insufficient-balance rejections as idempotent results without debiting.

The caller remains responsible for Telegram init-data verification and for
ensuring that `player_id` comes from the verified Telegram identity.

## Validation

The PostgreSQL integration tests run against an isolated PostgreSQL 16 service
in GitHub Actions. They cover successful hit/reward accounting, exact retry
idempotency, insufficient-balance behavior, and two players competing for one
fish. They are not a 100,000-concurrent-player load test.

## Known limitations before production integration

- The service is not wired into FastAPI, Telegram authentication, or the live
  Mini App.
- It uses a caller-supplied psycopg connection factory; connection pooling,
  bounded retry for deadlocks/serialization failures, timeouts, and operational
  telemetry still need design and tests.
- The shared-world fish movement loop, realtime fan-out, and multi-instance
  synchronization are not implemented here.
- No SQLite-to-PostgreSQL data migration or cutover is included.
- Only virtual coins are supported; no deposits, withdrawals, birr, or cash
  prizes are implemented.
- A runtime database role with least-privilege grants must be provisioned
  separately and verified before integration.

## Local test command

Install `psycopg[binary]==3.2.3`, apply
`migrations/postgres/001_shared_world_ledger.sql` to an isolated PostgreSQL
database, set `TEST_DATABASE_URL`, then run:

```sh
python -m unittest discover -s tests -p "test_postgres_shot_service.py" -v
```
