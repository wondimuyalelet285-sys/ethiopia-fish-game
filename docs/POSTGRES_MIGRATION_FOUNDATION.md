# PostgreSQL migration foundation

## Status

Draft schema only. This is not connected to the running FastAPI service and has not been applied to any database. The live service remains on SQLite. Do not run this migration against production until a PostgreSQL instance, backup, migration runner, and rollback/recovery procedure are ready.

## Scope

The migration in `migrations/postgres/001_shared_world_ledger.sql` establishes:

- Telegram user identities and non-negative virtual-coin accounts.
- An append-only virtual-coin ledger with reason constraints and command-level uniqueness.
- A single logical world sequence and persisted fish entities.
- Durable shot-command records keyed by (player_id, command_id), including the original response for safe retries.

No birr, deposits, withdrawals, cash prizes, or payment provider is represented.

## Required transaction for a shot

The future application service must perform the following in one PostgreSQL transaction:

1. Insert the shot command row using its unique (player_id, command_id). If it already exists, return its stored result and do not charge again.
2. Lock the player's coin account with `SELECT ... FOR UPDATE`.
3. Reject the command if the account is missing or has insufficient balance.
4. Resolve the hit against authoritative fish state and lock the selected fish row. A fish may be consumed by only one successful shot.
5. Insert the negative `shot_cost` ledger row and, if applicable, the positive `fish_reward` row. The partial unique index prevents duplicate posting of either reason for the same command. Record each row's `balance_after` using the balance after that individual ledger movement.
6. Update the cached account balance and store the final response JSON in `shot_commands`.
7. Commit. On any exception, roll back all effects.

Use a consistent lock order (command, account, fish) in every code path to reduce deadlocks. Retry serialization failures/deadlocks with bounded backoff. Never trust a client-supplied reward or hit result.

## Important design notes

- The account balance is a cache; ledger entries are the audit trail. Reconciliation must periodically verify that the account balance equals the opening grant plus all ledger deltas.
- The migration revokes UPDATE, DELETE, and TRUNCATE on the ledger from PUBLIC. Create a dedicated least-privilege application role and explicitly grant only the required SELECT/INSERT privileges; keep schema ownership separate from the runtime role.
- Do not expire idempotency records until the replay protection retention policy is explicitly designed. For financial-like virtual balances, durable records are preferred.
- Add retention/partitioning only after measuring write volume and defining audit requirements.
- The schema is a foundation, not a 100,000-player capacity claim. Redis, realtime gateways, simulation partitioning, operational monitoring, and load/failure testing remain separate work.
- A safe SQLite-to-PostgreSQL migration needs a write freeze or dual-write/cutover plan, row-count and balance reconciliation, backup verification, and a tested rollback path.

## Database role and privilege gate

**Deployment blocker:** the staging launcher now requires separate
`WEB_DATABASE_URL`, `WORLD_TICK_DATABASE_URL`, and
`OUTBOX_WORKER_DATABASE_URL` credentials, and rejects shared `DATABASE_URL`
settings or credentials belonging to another role. This validates configuration
separation only; it does not prove that the PostgreSQL users have the table
privileges below. Create and verify least-privilege roles on the actual staging
database before deployment. Never grant every process owner or superuser access.

Create database roles separately from the migration owner, then grant only the
permissions required by each process. The following is the intended minimum
access matrix; validate it against integration tests before issuing grants:

| Role | Required table access |
|---|---|
| Web gateway | `SELECT` on `players`, `game_worlds`, and `world_fish` for ban checks and authoritative snapshots. |
| World tick | `SELECT` on `game_worlds` and `world_fish`; `UPDATE` on those two tables; `INSERT` on `world_event_outbox`. |
| Outbox worker | `SELECT` and `UPDATE` on `world_event_outbox` only. |
| Shot-command service | `SELECT` on `players`, `coin_accounts`, `game_worlds`, and `world_fish`; `SELECT`, `INSERT`, and `UPDATE` on `shot_commands`; `INSERT` on `coin_ledger` and `world_event_outbox`; `UPDATE` on `coin_accounts` and `game_worlds`; `DELETE` on `world_fish`. |
| Future shot-command service | `SELECT` on `players`, `coin_accounts`, `game_worlds`, and `world_fish`; `INSERT` on `shot_commands`, `coin_ledger`, and `world_event_outbox`; `UPDATE` on `coin_accounts`, `game_worlds`, and `shot_commands`; `DELETE` on `world_fish` only. |

The ledger must remain append-only for runtime roles: grant `SELECT` and
`INSERT` only, never `UPDATE`, `DELETE`, or `TRUNCATE`. Keep schema
ownership and migration privileges separate from all runtime credentials.
Do not grant broad schema/table privileges to `PUBLIC`. Verify actual grants
with PostgreSQL catalog queries and negative permission tests for every role.
The future shot-command role is not currently wired into the staging launcher. Migrations `003_runtime_roles.sql` and `004_shot_runtime_role.sql` create non-login group roles and grant the Web, World Tick, Outbox Worker, and Shot-command permissions above. Provision distinct login roles in the staging secret manager and grant each login role membership in exactly one matching group role; do not give login roles direct table grants. CI checks effective allow/deny privileges with `SET ROLE` against disposable PostgreSQL, but operators must repeat the checks using actual staging login credentials.

## Next implementation steps

1. CI applies all ordered migrations 001–007 to an ephemeral PostgreSQL service and checks effective allow/deny privileges for each non-login runtime group role. Before staging deployment, provision separate login roles, grant membership in exactly one group role, and repeat positive/negative checks using the actual role credentials.
2. Implement transaction-safe ledger operations and idempotent shot command handling.
3. Add a one-time, reconciled import of existing players and virtual balances.
4. Integrate authenticated game commands only after those tests pass.
