"""Read-only preflight validation for a legacy SQLite fish-game database.

This utility never writes to SQLite or PostgreSQL and never prints player data.
It is a rehearsal aid, not a data migration or production cutover tool.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


REQUIRED_COLUMNS = {"user_id", "username", "coins", "banned", "created_at"}
POSTGRES_BIGINT_MAX = 9_223_372_036_854_775_807


class PreflightError(ValueError):
    pass


def inspect_sqlite_database(path: str | Path) -> dict[str, Any]:
    db_path = Path(path)
    if not db_path.is_file():
        raise PreflightError("SQLite database file does not exist")

    uri = db_path.resolve().as_uri() + "?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        try:
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise PreflightError("SQLite integrity_check did not return ok")

            table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='players'"
            ).fetchone()
            if table is None:
                raise PreflightError("Required players table is missing")

            columns = {
                row["name"] for row in conn.execute("PRAGMA table_info(players)")
            }
            missing = REQUIRED_COLUMNS - columns
            if missing:
                raise PreflightError(
                    "players table is missing required columns: " + ", ".join(sorted(missing))
                )

            distinct_ids = conn.execute(
                "SELECT COUNT(DISTINCT user_id) FROM players"
            ).fetchone()[0]
            rows = conn.execute(
                "SELECT user_id, username, coins, banned, created_at FROM players"
            )
            count = 0
            total_coins = 0
            min_coins = None
            max_coins = None
            banned_count = 0
            for row in rows:
                count += 1
                user_id, username, coins, banned, created_at = tuple(row)
                if type(user_id) is not int or not 1 <= user_id <= POSTGRES_BIGINT_MAX:
                    raise PreflightError("players contains an invalid user_id")
                if not isinstance(username, str) or len(username) > 64:
                    raise PreflightError("players contains an invalid username")
                if type(coins) is not int or not 0 <= coins <= POSTGRES_BIGINT_MAX:
                    raise PreflightError("players contains an invalid coin balance")
                if type(banned) is not int or banned not in (0, 1):
                    raise PreflightError("players contains an invalid banned flag")
                if type(created_at) is not int or created_at <= 0:
                    raise PreflightError("players contains an invalid created_at timestamp")
                try:
                    datetime.fromtimestamp(created_at, tz=timezone.utc)
                except (OverflowError, OSError, ValueError) as exc:
                    raise PreflightError(
                        "players contains a created_at timestamp outside the supported UTC range"
                    ) from exc
                total_coins += coins
                min_coins = coins if min_coins is None else min(min_coins, coins)
                max_coins = coins if max_coins is None else max(max_coins, coins)
                banned_count += banned

            if distinct_ids != count:
                raise PreflightError("players contains duplicate user_id values")

            return {
                "ok": True,
                "integrity_check": integrity,
                "player_count": count,
                "distinct_player_ids": distinct_ids,
                "total_virtual_coins": total_coins,
                "min_virtual_coins": min_coins,
                "max_virtual_coins": max_coins,
                "banned_players": banned_count,
                "unbanned_players": count - banned_count,
                "migration_writes_performed": 0,
            }
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise PreflightError("Unable to read a valid SQLite players database") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sqlite_path", help="Path to a copied SQLite backup (read-only)")
    args = parser.parse_args()
    try:
        result = inspect_sqlite_database(args.sqlite_path)
    except PreflightError as exc:
        parser.exit(2, f"Preflight failed: {exc}\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
