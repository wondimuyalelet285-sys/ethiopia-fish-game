"""Import a validated legacy SQLite backup into an empty PostgreSQL staging database.

This is a one-time staging rehearsal tool, not a production cutover command.
It never prints player-level data or connection credentials.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from scripts.validate_sqlite_migration_source import (
    PreflightError,
    inspect_sqlite_database,
)


INSERT_BATCH_SIZE = 1000


def import_rows(source_rows, target_cursor, *, batch_size: int = INSERT_BATCH_SIZE) -> tuple[int, int]:
    """Insert source players, exact cached balances, and opening audit entries."""
    if batch_size < 1:
        raise ValueError("batch_size must be positive")

    player_batch = []
    account_batch = []
    ledger_batch = []
    imported = 0
    positive_openings = 0

    def flush():
        nonlocal player_batch, account_batch, ledger_batch
        if not player_batch:
            return
        target_cursor.executemany(
            "INSERT INTO players (user_id, username, banned, created_at) "
            "VALUES (%s, %s, %s, to_timestamp(%s))",
            player_batch,
        )
        target_cursor.executemany(
            "INSERT INTO coin_accounts (user_id, balance) VALUES (%s, %s)",
            account_batch,
        )
        if ledger_batch:
            target_cursor.executemany(
                "INSERT INTO coin_ledger (user_id, delta, balance_after, reason) "
                "VALUES (%s, %s, %s, 'admin_adjustment')",
                ledger_batch,
            )
        player_batch = []
        account_batch = []
        ledger_batch = []

    for user_id, username, coins, banned, created_at in source_rows:
        player_batch.append((user_id, username, bool(banned), created_at))
        account_batch.append((user_id, coins))
        if coins > 0:
            ledger_batch.append((user_id, coins, coins))
            positive_openings += 1
        imported += 1
        if len(player_batch) >= batch_size:
            flush()
    flush()
    return imported, positive_openings


def import_sqlite_to_postgres(sqlite_path: str | Path, database_url: str) -> dict[str, Any]:
    """Import only into an empty staging target, atomically and without overwrites."""
    summary = inspect_sqlite_database(sqlite_path)
    db_path = Path(sqlite_path)
    sqlite_uri = db_path.resolve().as_uri() + "?mode=ro"

    try:
        import psycopg
    except ImportError as exc:
        raise RuntimeError("psycopg is required; install requirements-staging.txt") from exc

    try:
        with closing(sqlite3.connect(sqlite_uri, uri=True)) as source_conn:
            source_rows = source_conn.execute(
                "SELECT user_id, username, coins, banned, created_at "
                "FROM players ORDER BY user_id"
            )
            with psycopg.connect(database_url) as target_conn:
                with target_conn.transaction():
                    with target_conn.cursor() as cursor:
                        # Block concurrent writers while checking and importing.
                        cursor.execute(
                            "LOCK TABLE players, coin_accounts, coin_ledger IN EXCLUSIVE MODE"
                        )
                        cursor.execute(
                            "SELECT "
                            "(SELECT COUNT(*) FROM players), "
                            "(SELECT COUNT(*) FROM coin_accounts), "
                            "(SELECT COUNT(*) FROM coin_ledger)"
                        )
                        if cursor.fetchone() != (0, 0, 0):
                            raise RuntimeError(
                                "Staging import target must have empty players, coin_accounts, and coin_ledger tables"
                            )
                        imported, positive_openings = import_rows(source_rows, cursor)
                        if imported != summary["player_count"]:
                            raise RuntimeError("Source player count changed during import")
                return {
                    "ok": True,
                    "players_imported": imported,
                    "positive_balance_opening_entries": positive_openings,
                    "migration_writes_performed": imported,
                }
    except (sqlite3.Error, psycopg.Error) as exc:
        raise RuntimeError(
            "Import failed and the PostgreSQL transaction was rolled back"
        ) from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sqlite_path", help="Path to a copied SQLite backup (read-only)")
    parser.add_argument(
        "--database-url-env",
        default="STAGING_IMPORT_DATABASE_URL",
        help="Environment variable containing the staging PostgreSQL URL",
    )
    args = parser.parse_args()
    database_url = os.environ.get(args.database_url_env)
    if not database_url:
        parser.exit(2, f"Missing required environment variable: {args.database_url_env}\\n")

    try:
        report = import_sqlite_to_postgres(args.sqlite_path, database_url)
    except (PreflightError, RuntimeError) as exc:
        parser.exit(2, f"Import failed: {exc}\\n")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
