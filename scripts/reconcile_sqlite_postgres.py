"""Read-only reconciliation of a copied SQLite source and a staged PostgreSQL import.

Run only against an isolated, freshly imported staging database before player traffic.
The PostgreSQL connection is forced into a read-only transaction. No secrets or
player-level values are printed.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import json
import os
import sqlite3
from pathlib import Path
from typing import Any, Iterable

from scripts.validate_sqlite_migration_source import (
    PreflightError,
    inspect_sqlite_database,
)


TARGET_QUERY = """
SELECT
    p.user_id,
    p.username,
    p.banned,
    EXTRACT(EPOCH FROM p.created_at)::numeric,
    ca.user_id,
    ca.balance,
    COUNT(cl.ledger_id)::bigint,
    COUNT(cl.ledger_id) FILTER (WHERE cl.reason = 'admin_adjustment')::bigint,
    COALESCE(SUM(cl.delta) FILTER (WHERE cl.reason = 'admin_adjustment'), 0)::bigint,
    COALESCE(MAX(cl.balance_after) FILTER (WHERE cl.reason = 'admin_adjustment'), 0)::bigint,
    COUNT(cl.ledger_id) FILTER (WHERE cl.reason <> 'admin_adjustment')::bigint
FROM players AS p
LEFT JOIN coin_accounts AS ca ON ca.user_id = p.user_id
LEFT JOIN coin_ledger AS cl ON cl.user_id = p.user_id
GROUP BY p.user_id, p.username, p.banned, p.created_at, ca.user_id, ca.balance
ORDER BY p.user_id
"""


def reconcile_player_streams(
    source_rows: Iterable[tuple[Any, ...]],
    target_rows: Iterable[tuple[Any, ...]],
    *,
    orphan_account_count: int = 0,
) -> dict[str, Any]:
    """Compare ordered source and target streams without returning player identifiers.

    Source tuple: user_id, username, coins, banned, created_at.
    Target tuple: user_id, username, banned, created_epoch, account_user_id,
    balance, ledger_count, opening_count, opening_delta, opening_balance_after,
    other_ledger_count.
    """
    source_iter = iter(source_rows)
    target_iter = iter(target_rows)
    source = next(source_iter, None)
    target = next(target_iter, None)
    compared = missing = extra = mismatched = 0

    while source is not None and target is not None:
        source_id = source[0]
        target_id = target[0]
        if source_id < target_id:
            missing += 1
            source = next(source_iter, None)
            continue
        if target_id < source_id:
            extra += 1
            target = next(target_iter, None)
            continue

        compared += 1
        (
            _, source_username, source_balance,
            source_banned, source_created,
        ) = source
        (
            _, target_username, target_banned, target_created,
            account_id, target_balance, ledger_count, opening_count,
            opening_delta, opening_balance_after, other_ledger_count,
        ) = target

        valid = (
            source_username == target_username
            and bool(source_banned) == target_banned
            and source_created == target_created
            and account_id == source_id
            and target_balance == source_balance
        )
        if source_balance > 0:
            valid = valid and (
                ledger_count == 1
                and opening_count == 1
                and opening_delta == source_balance
                and opening_balance_after == source_balance
                and other_ledger_count == 0
            )
        else:
            valid = valid and ledger_count == 0

        if not valid:
            mismatched += 1
        source = next(source_iter, None)
        target = next(target_iter, None)

    while source is not None:
        missing += 1
        source = next(source_iter, None)
    while target is not None:
        extra += 1
        target = next(target_iter, None)

    ok = not (missing or extra or mismatched or orphan_account_count)
    return {
        "ok": ok,
        "players_compared": compared,
        "missing_target_players": missing,
        "extra_target_players": extra,
        "mismatched_players": mismatched,
        "orphan_coin_accounts": orphan_account_count,
        "migration_writes_performed": 0,
    }


def reconcile_databases(sqlite_path: str | Path, database_url: str) -> dict[str, Any]:
    """Reconcile source SQLite against a fresh PostgreSQL import in read-only mode."""
    inspect_sqlite_database(sqlite_path)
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
                target_conn.execute("SET TRANSACTION READ ONLY")
                orphan_count = target_conn.execute(
                    """
                    SELECT COUNT(*)
                    FROM coin_accounts AS ca
                    LEFT JOIN players AS p ON p.user_id = ca.user_id
                    WHERE p.user_id IS NULL
                    """
                ).fetchone()[0]

                with target_conn.cursor(name="fish_game_reconciliation") as target_cursor:
                    target_cursor.execute(TARGET_QUERY)

                    def target_stream():
                        while True:
                            batch = target_cursor.fetchmany(1000)
                            if not batch:
                                break
                            yield from batch

                    return reconcile_player_streams(
                        source_rows, target_stream(),
                        orphan_account_count=orphan_count,
                    )
    except (sqlite3.Error, psycopg.Error) as exc:
        raise RuntimeError(
            "Reconciliation could not safely read both databases; no writes were performed"
        ) from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sqlite_path", help="Path to a copied SQLite backup (read-only)")
    parser.add_argument(
        "--database-url-env",
        default="STAGING_RECONCILIATION_DATABASE_URL",
        help="Environment variable containing the staging PostgreSQL URL",
    )
    args = parser.parse_args()
    database_url = os.environ.get(args.database_url_env)
    if not database_url:
        parser.exit(2, f"Missing required environment variable: {args.database_url_env}\n")

    try:
        report = reconcile_databases(args.sqlite_path, database_url)
    except (PreflightError, RuntimeError) as exc:
        parser.exit(2, f"Reconciliation failed: {exc}\n")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
