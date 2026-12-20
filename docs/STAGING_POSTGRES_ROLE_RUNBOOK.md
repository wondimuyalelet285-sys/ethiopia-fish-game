# PostgreSQL staging login roles and privilege verification

This is an operator runbook for the isolated staging database only. It does not
authorize production database changes, a merge, or a live Render deployment.
Use a dedicated staging database and a separate migration-owner connection.

## Important distinction

Migrations 003 and 004 create non-login group roles:
- `fish_web_runtime`
- `fish_world_tick_runtime`
- `fish_outbox_runtime`
- `fish_shot_runtime`

They do not create service login accounts or passwords. CI verifies the group
roles with `SET ROLE` on disposable PostgreSQL. Before staging startup, create
four separate LOGIN roles, grant each membership in exactly one matching group
role, and test using the actual service login credentials.

Do not use the migration-owner account as an application credential. Do not
share a login between processes. Do not set generic `DATABASE_URL`.

## 1. Confirm the target database

Connect using the migration-owner account and verify the database identity
before making changes:

```sql
SELECT current_database(), current_user, inet_server_addr(), version();
```

The database name, host, and environment record must clearly identify staging.
If there is any uncertainty that this is the isolated staging database, stop.

Apply migrations 001 through 015 in numerical order using the repository's
guarded staging migration runner. Do not apply them to the live SQLite service
or a production database. Confirm all fifteen migrations completed
successfully, including migration 008's narrowly scoped INSERT grants on
`players` and `coin_accounts` for the shot-command role's first-login
provisioning flow, and migration 015's world-tick INSERT/DELETE grants on
`world_fish`.

## 2. Create four separate LOGIN roles

As a database administrator for the staging database, create non-privileged
login roles. The following is a role template; run it only after confirming the
target database is staging:

```sql
CREATE ROLE fish_web_login LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE fish_world_tick_login LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE fish_outbox_login LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE fish_shot_login LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

GRANT fish_web_runtime TO fish_web_login;
GRANT fish_world_tick_runtime TO fish_world_tick_login;
GRANT fish_outbox_runtime TO fish_outbox_login;
GRANT fish_shot_runtime TO fish_shot_login;
```

Set each password interactively with the psql command `\password role_name`
(one command per login), or use the provider's secret-management workflow.
Do not place passwords in SQL files, shell history, GitHub, chat, screenshots,
or logs. Store each connection URL only in the matching staging service's
secret manager.

The logins should inherit their one group role's grants; do not use NOINHERIT
unless the application explicitly issues and tests SET ROLE on every
connection. Do not grant any other runtime group role to a login.

## 3. Verify membership and account flags

Run as the migration owner:

```sql
SELECT
  member.rolname AS login_role,
  parent.rolname AS granted_group_role,
  login.rolcanlogin,
  login.rolsuper,
  login.rolcreatedb,
  login.rolcreaterole,
  login.rolreplication,
  login.rolbypassrls,
  login.rolinherit
FROM pg_auth_members m
JOIN pg_roles parent ON parent.oid = m.roleid
JOIN pg_roles member ON member.oid = m.member
JOIN pg_roles login ON login.oid = member.oid
WHERE member.rolname IN (
  'fish_web_login', 'fish_world_tick_login',
  'fish_outbox_login', 'fish_shot_login'
)
ORDER BY member.rolname, parent.rolname;
```

Expected: exactly one membership row per login; each login has LOGIN and
INHERIT enabled and all elevated flags disabled. Each login must map only to
its matching group role. Investigate and revoke any unexpected membership.

## 4. Verify effective table privileges using real credentials

Connect separately using each service's actual staging login URL. Do not use
the migration owner for this test. Run the following query in each connection:

```sql
SELECT current_user,
       has_table_privilege(current_user, 'players', 'SELECT') AS players_select,
       has_table_privilege(current_user, 'players', 'UPDATE') AS players_update,
       has_table_privilege(current_user, 'coin_accounts', 'SELECT') AS accounts_select,
       has_table_privilege(current_user, 'coin_accounts', 'UPDATE') AS accounts_update,
       has_table_privilege(current_user, 'coin_ledger', 'SELECT') AS ledger_select,
       has_table_privilege(current_user, 'coin_ledger', 'INSERT') AS ledger_insert,
       has_table_privilege(current_user, 'coin_ledger', 'UPDATE') AS ledger_update,
       has_table_privilege(current_user, 'coin_ledger', 'DELETE') AS ledger_delete,
       has_table_privilege(current_user, 'game_worlds', 'UPDATE') AS worlds_update,
       has_table_privilege(current_user, 'world_fish', 'DELETE') AS fish_delete,
       has_table_privilege(current_user, 'shot_commands', 'INSERT') AS shots_insert,
       has_table_privilege(current_user, 'world_event_outbox', 'UPDATE') AS outbox_update;
```

Compare every result against the policy matrix below. This query is a compact
spot check, not a substitute for the full allow/deny matrix in
`tests/test_postgres_runtime_roles.py`. Repeat the complete test matrix using
the actual staging login roles, or an equivalent controlled operator script.

### Expected table policy

| Table | Web | World tick | Outbox worker | Shot command |
|---|---|---|---|---|
| players | SELECT | None | None | SELECT, INSERT |
| coin_accounts | None | None | None | SELECT, INSERT, UPDATE |
| coin_ledger | None | None | None | INSERT only |
| game_worlds | SELECT | SELECT, UPDATE | None | SELECT, UPDATE |
| world_fish | SELECT | SELECT, INSERT, UPDATE, DELETE | None | SELECT, DELETE |
| shot_commands | None | None | None | SELECT, INSERT, UPDATE |
| world_event_outbox | None | INSERT | SELECT, UPDATE | INSERT |

For every role, verify denied privileges too. In particular:
- Web cannot read accounts/ledger, write player/world state, or access outbox.
- World tick cannot access players, accounts, ledger, or shot commands; it can
  only insert outbox events, not read/update/delete them.
- Outbox worker can only select/update outbox rows; it cannot alter game state.
- Shot command may INSERT a new player identity and coin account only for the
  authenticated first-login provisioning flow. It cannot UPDATE or DELETE
  player identity, DELETE accounts, update or delete ledger rows, insert/update
  fish, delete shot commands, or read/update/delete outbox rows.

## 5. Verify append-only ledger and sequence access

The coin ledger is the virtual-coin audit trail. Runtime roles must never have
UPDATE, DELETE, or TRUNCATE on it. The shot service may INSERT; no other runtime
role should have ledger access unless the reviewed application design changes.

Check table grants for all roles and check sequence privileges separately.
The shot login needs USAGE on `coin_ledger_ledger_id_seq` and
`world_event_outbox_outbox_id_seq`; the world-tick login needs USAGE on
`world_event_outbox_outbox_id_seq`. Web and outbox logins should not receive
unneeded sequence permissions.

Also verify no unexpected PUBLIC table privileges remain:

```sql
SELECT table_name, privilege_type
FROM information_schema.table_privileges
WHERE grantee = 'PUBLIC'
  AND table_schema = 'public'
  AND table_name IN (
    'players', 'coin_accounts', 'coin_ledger', 'game_worlds',
    'world_fish', 'shot_commands', 'world_event_outbox'
  )
ORDER BY table_name, privilege_type;
```

Expected: zero rows. Check schema privileges too; runtime roles need USAGE on
schema public but should not have CREATE. Do not grant broad privileges to
PUBLIC or runtime roles.

## 6. Configure service-specific connection URLs

Store TLS-required PostgreSQL URLs only in the corresponding staging service:

- Web: `WEB_DATABASE_URL` -> `fish_web_login`
- World tick: `WORLD_TICK_DATABASE_URL` -> `fish_world_tick_login`
- Outbox: `OUTBOX_WORKER_DATABASE_URL` -> `fish_outbox_login`
- Shot command: `SHOT_COMMAND_DATABASE_URL` -> `fish_shot_login`

Each URL must use `sslmode=require` or stronger. Never expose database URLs
to the browser or put them in source control. The shot-command process receives
no Redis URL. Every service must also pass the staging-only environment
preflight in `docs/STAGING_LAUNCHER.md`.

## 7. Acceptance gates before starting any process

- [ ] Actual login membership is exactly one matching group role per service.
- [ ] Login roles are not superusers, database creators, role creators,
      replication roles, or RLS bypass roles.
- [ ] Positive and negative effective privilege checks pass with each real
      staging login credential.
- [ ] Ledger UPDATE, DELETE, and TRUNCATE are denied to every runtime login.
- [ ] Unneeded sequence access and all unexpected PUBLIC grants are absent.
- [ ] Database TLS is required and credentials are stored only in the provider
      secret manager.
- [ ] Staging backup is verified and a restore test has succeeded.
- [ ] No production database, live Render service, or live Telegram bot token
      is used.

If any test fails, stop. Do not start staging processes or broaden grants to
make a test pass without reviewing the application code and security model.

## Current boundary

This document is a preparation guide. It does not create database roles,
passwords, databases, backups, or cloud services. CI's disposable PostgreSQL
tests are not proof that actual staging credentials have been verified.
The live application remains on SQLite and is not modified by this runbook.
The 100,000-concurrent-player target remains unproven until measured load and
failure tests demonstrate it.
