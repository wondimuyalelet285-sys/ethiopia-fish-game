# SQLite to PostgreSQL cutover runbook

## Status and safety boundary

This is an operator runbook for a future, isolated staging rehearsal first. It
has not been executed. It does not authorize reading or modifying the live
Render database, changing the live bot, merging the staging branch, or
provisioning paid infrastructure. The current Render application continues to
use SQLite. Do not point any step in this document at production until the
owner has explicitly approved a separate production migration plan.

The current SQLite database contains player identity, username, virtual-coin
balance, ban state, creation time, and a small settings table. It does not
contain a transaction history. The PostgreSQL design stores balances in
`coin_accounts` and audit movements in the append-only `coin_ledger`.

## Migration policy

- Preserve every player's Telegram numeric ID, username, current virtual-coin
  balance, ban flag, and creation timestamp.
- Preserve the exact balance. Do not issue another 500-coin welcome grant to
  imported accounts.
- Since SQLite has no historical ledger, represent each imported positive
  opening balance with one `admin_adjustment` ledger row whose delta and
  `balance_after` equal that opening balance. A zero balance gets no ledger
  row. This records the imported opening position without inventing past shots,
  rewards, deposits, or withdrawals.
- Never convert balances to birr or imply cash value. The game remains
  virtual-coins-only.
- Do not migrate the old `settings` rows as player funds. Review settings
  separately; the new shot API validates a client-selected virtual-coin amount
  from 1 to 50 and does not currently consume the legacy `shot_cost` or
  `daily_bonus` keys.
- Reject the migration if any player ID, balance, username, timestamp, or row
  count cannot be represented safely.

## Phase A — rehearse in isolated staging

1. Provision a disposable PostgreSQL staging database and its four distinct
   least-privilege login roles. Apply migrations 001–008 using a separate
   migration-owner credential.
2. Create and seed the initial `game_worlds` row and the initial world state
   using the reviewed staging seed procedure. Verify all role grants using the
   actual staging login credentials.
3. Take a consistent SQLite backup using SQLite's online backup API while the
   source application is quiesced. Do not copy only the main database file
   while WAL writes may be active. Record the backup filename, byte size,
   timestamp, and SHA-256 digest. Keep the original unchanged.
4. Open the backup read-only and run `PRAGMA integrity_check`; require exactly
   `ok`. Then run the read-only preflight utility:
   `python scripts/validate_sqlite_migration_source.py /path/to/copied-backup.db`.
   It reports aggregate counts only and rejects invalid rows; it does not write
   to either database or display player-level information. Save its JSON output
   with the backup digest as the rehearsal evidence. Record source counts and aggregates:
   - player row count;
   - sum, minimum, and maximum of `coins`;
   - counts of banned and unbanned players;
   - count of rows with invalid/non-positive `user_id`, negative balances,
     over-64-character usernames, or invalid creation timestamps.
5. Import in a single PostgreSQL transaction using a dedicated one-time
   migration credential, not any runtime login:
   - insert `players(user_id, username, banned, created_at)`;
   - insert `coin_accounts(user_id, balance)` with the exact SQLite balance;
   - for each positive balance, insert exactly one
     `coin_ledger(user_id, delta, balance_after, reason)` row with
     `delta = balance`, `balance_after = balance`, and
     `reason = 'admin_adjustment'`;
   - for zero balances, insert no opening ledger row;
   - do not create `shot_commands` or fabricate fish, shot, reward, or outbox
     history.
6. Commit only if all validation checks pass. Otherwise roll back the entire
   import and investigate the rejected records. Never silently truncate IDs,
   balances, or usernames.
7. Reconcile source and target before accepting staging:
   - identical player count and distinct user-ID count;
   - identical per-player username, ban state, and balance;
   - identical total coin balance, minimum and maximum balance;
   - exactly one account per player;
   - exactly one opening ledger row for every positive imported balance and
     none for zero balances;
   - for every account, `coin_accounts.balance` equals the sum of its imported
     opening ledger deltas;
   - no duplicate IDs, negative balances, or orphan accounts.
8. Test the migrated staging copy with real Telegram test accounts, ban checks,
   balance reads, first-login behavior, shot idempotency, and the role
   permission deny-tests. Verify that a returning imported player does not
   receive another 500 coins.
9. Repeat the rehearsal from a fresh SQLite backup at least once. Record the
   measured backup, import, reconciliation, and rollback durations.

## Phase B — production cutover design (approval required)

A production cutover must be a separately approved maintenance operation.
Before scheduling it, choose and test one write-freeze strategy:

- stop the live application and bot webhook processing, then take the final
  SQLite online backup; or
- implement and test a controlled dual-write/change-capture mechanism with
  reconciliation. Do not improvise dual writes during cutover.

The preferred initial plan is a short write freeze because the current SQLite
application has no change log or dual-write mechanism. The exact downtime,
operator, maintenance notice, and rollback deadline must be agreed in advance.

During an approved cutover:

1. Confirm fresh verified backups and restore them into a separate test
   location before touching production.
2. Put the old service into maintenance mode and stop all balance-changing
   commands. Confirm there are no active writers.
3. Take the final consistent SQLite backup and record its SHA-256 digest.
4. Import into the dedicated production PostgreSQL database using the same
   rehearsed, one-transaction procedure and migration-only credential.
5. Run the full reconciliation from Phase A. Require exact equality before
   routing any player traffic to PostgreSQL.
6. Deploy the reviewed application and role configuration only after separate
   explicit deployment approval. Verify health, readiness, Telegram
   authentication, account balances, and one controlled virtual-coin shot.
7. Keep the original SQLite backup immutable and access-restricted throughout
   the agreed rollback window. Do not allow old SQLite and new PostgreSQL
   writers to run concurrently.

## Rollback

If reconciliation fails or acceptance checks fail before players are allowed
to write to PostgreSQL, keep the new service offline, preserve logs without
secrets, discard or quarantine the failed target database, and restore the
previous live service against the untouched SQLite database.

If any player writes have been accepted by PostgreSQL after cutover, do not
simply switch back to the old SQLite file: that would lose those writes.
Freeze traffic, export and reconcile every post-cutover virtual-coin movement,
and obtain an explicit recovery decision before any rollback. A reverse
migration must be designed and tested before production cutover if that
scenario is in scope.

## Required evidence before production approval

- Successful repeatable staging rehearsals and archived reconciliation reports.
- Verified SQLite backup and restore, including SHA-256 and integrity check.
- Measured cutover and rollback durations within the approved maintenance
  window.
- Effective permission tests using actual production runtime login roles.
- Reviewed deployment, monitoring, incident response, and recovery ownership.
- Separate explicit approval for production provisioning, data migration,
  merge, and deployment. None is implied by this document or by green CI.
