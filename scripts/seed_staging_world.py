#!/usr/bin/env python3
"""Idempotently seed the isolated staging shared world (dry-run by default)."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Support direct execution as `python scripts/seed_staging_world.py`.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg
from psycopg.conninfo import conninfo_to_dict

from postgres_world_service import _new_entity

EXPECTED_DB = "ethiopia_fish_game_staging_db"
WORLD_ID = "ethiopia-public-ocean"
ADVISORY_LOCK_KEY = 731904262
INITIAL_ENTITY_COUNT = 4


def fail(message: str) -> "NoReturn":
    raise SystemExit(f"SAFETY CHECK FAILED: {message}")


def validated_dsn() -> tuple[str, str]:
    if os.getenv("FISH_GAME_ENV") != "staging":
        fail("set FISH_GAME_ENV=staging explicitly")
    dsn = os.getenv("FISH_STAGING_DATABASE_URL", "")
    if not dsn:
        fail("FISH_STAGING_DATABASE_URL is required; do not use DATABASE_URL")
    try:
        info = conninfo_to_dict(dsn)
    except Exception as exc:
        fail(f"database URL could not be parsed ({type(exc).__name__})")
    dbname = info.get("dbname") or info.get("database")
    host = (info.get("host") or "").lower()
    sslmode = (info.get("sslmode") or "").lower()
    if dbname != EXPECTED_DB:
        fail(f"database name must be exactly {EXPECTED_DB!r}")
    if not (host.startswith("dpg-") and "render.com" in host):
        fail("host must be the external hostname of the dedicated Render staging PostgreSQL database")
    if sslmode not in {"require", "verify-ca", "verify-full"}:
        fail("sslmode must require TLS (require, verify-ca, or verify-full)")
    return dsn, host


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="create the initial world if absent; default is dry-run")
    args = parser.parse_args()
    dsn, host = validated_dsn()

    with psycopg.connect(dsn, autocommit=True) as conn:
        identity = conn.execute(
            "SELECT current_database(), current_user"
        ).fetchone()
        if identity[0] != EXPECTED_DB:
            fail("connected database identity does not match the staging database")
        conn.execute("SELECT pg_advisory_lock(%s)", (ADVISORY_LOCK_KEY,))
        try:
            exists = conn.execute(
                "SELECT EXISTS (SELECT 1 FROM game_worlds WHERE world_id = %s)",
                (WORLD_ID,),
            ).fetchone()[0]
            print(f"Target: database={identity[0]}, host={host}, user={identity[1]}")
            if exists:
                count = conn.execute(
                    "SELECT count(*) FROM world_fish WHERE world_id = %s", (WORLD_ID,)
                ).fetchone()[0]
                print(f"World {WORLD_ID!r} already exists with {count} fish; no changes planned.")
                return 0
            print(f"World {WORLD_ID!r} is absent; initial seed will create {INITIAL_ENTITY_COUNT} entities.")
            if not args.apply:
                print("DRY RUN ONLY. No database rows were changed.")
                return 0

            entities = [_new_entity() for _ in range(INITIAL_ENTITY_COUNT)]
            with conn.transaction():
                conn.execute(
                    "INSERT INTO game_worlds (world_id) VALUES (%s) ON CONFLICT (world_id) DO NOTHING",
                    (WORLD_ID,),
                )
                # Recheck inside the transaction in case another operator seeded
                # the world after the initial read. Never append duplicate seed fish.
                created = conn.execute(
                    "SELECT sequence FROM game_worlds WHERE world_id = %s FOR UPDATE",
                    (WORLD_ID,),
                ).fetchone()
                if created is None:
                    fail("world row could not be created")
                existing_count = conn.execute(
                    "SELECT count(*) FROM world_fish WHERE world_id = %s", (WORLD_ID,)
                ).fetchone()[0]
                if existing_count:
                    print(f"World was seeded concurrently with {existing_count} fish; leaving it unchanged.")
                    return 0
                for entity in entities:
                    conn.execute(
                        """
                        INSERT INTO world_fish
                            (world_id, fish_id, entity_type, x, y, vx, vy, radius, reward)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (WORLD_ID, entity["fish_id"], entity["entity_type"],
                         entity["x"], entity["y"], entity["vx"], entity["vy"],
                         entity["radius"], entity["reward"]),
                    )
            print(f"SEEDED {WORLD_ID} with {len(entities)} initial entities.")
            return 0
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (ADVISORY_LOCK_KEY,))


if __name__ == "__main__":
    sys.exit(main())
