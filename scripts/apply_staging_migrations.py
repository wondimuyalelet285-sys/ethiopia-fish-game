#!/usr/bin/env python3
"""Safely apply numbered PostgreSQL migrations to the isolated Render staging DB.

Dry-run is the default. Use --apply only after reviewing the target and taking a backup.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict

REPO_ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = REPO_ROOT / "migrations" / "postgres"
EXPECTED_DB = "ethiopia_fish_game_staging_db"
ADVISORY_LOCK_KEY = 731904261


def fail(message: str) -> "NoReturn":
    raise SystemExit(f"SAFETY CHECK FAILED: {message}")


def migration_files() -> list[Path]:
    files = sorted(MIGRATIONS_DIR.glob("[0-9][0-9][0-9]_*.sql"))
    if not files:
        fail(f"No numbered SQL migrations found in {MIGRATIONS_DIR}")
    return files


def strip_outer_transaction(sql: str, path: Path) -> str:
    # Keep leading comments, but remove transaction markers so SQL and its
    # history row commit atomically together.
    begin = list(re.finditer(r"(?im)^\s*BEGIN;\s*$", sql))
    commit = list(re.finditer(r"(?im)^\s*COMMIT;\s*$", sql))
    if len(begin) != 1 or len(commit) != 1 or begin[0].start() >= commit[0].start():
        fail(f"{path.name} must contain exactly one BEGIN; followed by one COMMIT;")
    return (sql[:begin[0].start()] + sql[begin[0].end():commit[0].start()] + sql[commit[0].end():]).strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="actually apply pending migrations; default is dry-run")
    args = parser.parse_args()

    if os.getenv("FISH_GAME_ENV") != "staging":
        fail("set FISH_GAME_ENV=staging explicitly")
    dsn = os.getenv("FISH_STAGING_DATABASE_URL", "")
    if not dsn:
        fail("FISH_STAGING_DATABASE_URL is required; do not use DATABASE_URL")
    try:
        conninfo = conninfo_to_dict(dsn)
    except Exception as exc:
        fail(f"database URL could not be parsed ({type(exc).__name__})")

    dbname = conninfo.get("dbname") or conninfo.get("database")
    host = (conninfo.get("host") or "").lower()
    sslmode = (conninfo.get("sslmode") or "").lower()
    if dbname != EXPECTED_DB:
        fail(f"database name must be exactly {EXPECTED_DB!r}")
    if not (host.startswith("dpg-") and "render.com" in host):
        fail("host must be the external hostname of the dedicated Render staging PostgreSQL database")
    if sslmode not in {"require", "verify-ca", "verify-full"}:
        fail("sslmode must require TLS (require, verify-ca, or verify-full)")

    files = migration_files()
    pending: list[tuple[Path, str, str]] = []
    with psycopg.connect(dsn, autocommit=True) as conn:
        identity = conn.execute(
            "SELECT current_database(), inet_server_addr()::text, current_user"
        ).fetchone()
        if identity[0] != EXPECTED_DB:
            fail("connected database identity does not match the staging database")

        conn.execute("SELECT pg_advisory_lock(%s)", (ADVISORY_LOCK_KEY,))
        try:
            history_exists = conn.execute(
                "SELECT to_regclass('public.schema_migrations') IS NOT NULL"
            ).fetchone()[0]
            if history_exists:
                applied_rows = conn.execute(
                    "SELECT migration_name, sha256 FROM public.schema_migrations"
                ).fetchall()
            else:
                applied_rows = []
            applied = {name: digest.strip() for name, digest in applied_rows}

            if not applied:
                existing = conn.execute("""
                    SELECT count(*) FROM information_schema.tables
                    WHERE table_schema = 'public'
                      AND table_type = 'BASE TABLE'
                      AND table_name <> 'schema_migrations'
                """).fetchone()[0]
                if existing:
                    fail("database is not empty but has no migration history; refusing to guess its state")

            expected_names = {p.name for p in files}
            unknown = sorted(set(applied) - expected_names)
            if unknown:
                fail("database has migration records unknown to this code: " + ", ".join(unknown))

            for path in files:
                raw = path.read_text(encoding="utf-8")
                digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
                if path.name in applied:
                    if applied[path.name] != digest:
                        fail(f"checksum changed for already-applied migration {path.name}")
                    continue
                pending.append((path, digest, strip_outer_transaction(raw, path)))

            print(f"Target: database={identity[0]}, host={host}, user={identity[2]}")
            print(f"Migration files: {len(files)}; already applied: {len(applied)}; pending: {len(pending)}")
            for path, digest, _ in pending:
                print(f"  PENDING {path.name} sha256={digest}")
            if not args.apply:
                print("DRY RUN ONLY. No database objects or migration SQL were changed.")
                return 0

            if not history_exists:
                conn.execute("""
                    CREATE TABLE public.schema_migrations (
                        migration_name TEXT PRIMARY KEY,
                        sha256 CHAR(64) NOT NULL,
                        applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                """)

            if not pending:
                print("Nothing to apply.")
                return 0

            for path, digest, sql in pending:
                # DDL and migration-history row commit atomically per migration.
                with conn.transaction():
                    conn.execute(sql, prepare=False)
                    conn.execute(
                        "INSERT INTO public.schema_migrations (migration_name, sha256) VALUES (%s, %s)",
                        (path.name, digest),
                    )
                print(f"APPLIED {path.name}")
            print("All pending staging migrations applied successfully.")
            return 0
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (ADVISORY_LOCK_KEY,))


if __name__ == "__main__":
    sys.exit(main())
