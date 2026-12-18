"""Transaction-safe PostgreSQL shot service prototype.

This module is intentionally not wired into FastAPI or Render yet. Callers must
supply a trusted, verified Telegram player ID and a psycopg connection factory.
All balances, hit detection, fish rewards, and replay handling are server-side.
"""
from __future__ import annotations

import json
import math
import uuid
from typing import Any, Callable


class ShotRejected(ValueError):
    """Raised when a shot request is malformed."""


class PostgresShotService:
    def __init__(self, connect: Callable[[], Any], world_id: str = "ethiopia-public-ocean"):
        if not world_id:
            raise ValueError("world_id is required")
        self.connect = connect
        self.world_id = world_id

    def ensure_player_account(
        self, player_id: int, username: str = "", welcome_coins: int = 500
    ) -> dict[str, Any]:
        """Create a verified Telegram player and one welcome grant atomically.

        The unique player/account keys make concurrent first logins safe:
        only the transaction that inserts coin_accounts posts the welcome
        ledger entry. Existing accounts are never granted coins again.
        """
        if type(player_id) is not int or not 1 <= player_id <= 9_223_372_036_854_775_807:
            raise ShotRejected("player_id must be a positive PostgreSQL BIGINT")
        if not isinstance(username, str) or len(username) > 64:
            raise ShotRejected("username must be a string of at most 64 characters")
        if type(welcome_coins) is not int or not 1 <= welcome_coins <= 1_000_000_000:
            raise ShotRejected("welcome_coins must be a positive bounded integer")

        with self.connect() as conn:
            with conn.cursor() as cur:
                # Identity comes only from the already-verified Telegram initData.
                cur.execute(
                    """
                    INSERT INTO players(user_id, username)
                    VALUES (%s, %s)
                    ON CONFLICT (user_id) DO NOTHING
                    """,
                    (player_id, username),
                )
                cur.execute(
                    """
                    INSERT INTO coin_accounts(user_id, balance)
                    VALUES (%s, %s)
                    ON CONFLICT (user_id) DO NOTHING
                    RETURNING balance
                    """,
                    (player_id, welcome_coins),
                )
                created_account = cur.fetchone()
                if created_account is not None:
                    cur.execute(
                        """
                        INSERT INTO coin_ledger(user_id, delta, balance_after, reason)
                        VALUES (%s, %s, %s, 'welcome_grant')
                        """,
                        (player_id, welcome_coins, welcome_coins),
                    )
                cur.execute(
                    """
                    SELECT a.balance, p.banned
                    FROM coin_accounts AS a
                    JOIN players AS p ON p.user_id = a.user_id
                    WHERE a.user_id=%s
                    """,
                    (player_id,),
                )
                account = cur.fetchone()
                if account is None:
                    raise RuntimeError("player account provisioning did not create an account")
                return {
                    "ok": True,
                    "coins": int(account[0]),
                    "banned": bool(account[1]),
                    "welcome_granted": created_account is not None,
                }

    def get_balance(self, player_id: int) -> dict[str, Any]:
        """Return the authenticated player's virtual-coin balance without mutation."""
        if type(player_id) is not int or not 1 <= player_id <= 9_223_372_036_854_775_807:
            raise ShotRejected("player_id must be a positive PostgreSQL BIGINT")
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT a.balance, p.banned
                    FROM coin_accounts AS a
                    JOIN players AS p ON p.user_id = a.user_id
                    WHERE a.user_id=%s
                    """,
                    (player_id,),
                )
                account = cur.fetchone()
                if account is None:
                    return {"ok": False, "error": "account_not_found"}
                return {
                    "ok": True,
                    "coins": int(account[0]),
                    "banned": bool(account[1]),
                }

    def fire(
        self,
        player_id: int,
        command_id: str,
        x: float,
        y: float,
        amount: int,
    ) -> dict[str, Any]:
        if type(player_id) is not int or not 1 <= player_id <= 9_223_372_036_854_775_807:
            raise ShotRejected("player_id must be a positive PostgreSQL BIGINT")
        if type(amount) is not int or not 1 <= amount <= 50:
            raise ShotRejected("amount must be an integer from 1 to 50")
        if type(x) not in (int, float) or type(y) not in (int, float):
            raise ShotRejected("coordinates must be numbers")
        x, y = float(x), float(y)
        if not math.isfinite(x) or not math.isfinite(y) or not (0 <= x <= 1 and 0 <= y <= 1):
            raise ShotRejected("coordinates must be finite values from 0 to 1")
        try:
            command_uuid = str(uuid.UUID(str(command_id)))
        except (ValueError, TypeError, AttributeError) as exc:
            raise ShotRejected("command_id must be a UUID") from exc

        # psycopg connection context commits on success and rolls back on error.
        with self.connect() as conn:
            with conn.cursor() as cur:
                # Lock the player row before inserting shot_commands. The
                # command's foreign key takes a KEY SHARE lock on players;
                # acquiring FOR UPDATE only afterwards can deadlock when two
                # distinct commands for the same player race to upgrade locks.
                cur.execute(
                    "SELECT user_id FROM players WHERE user_id=%s FOR UPDATE",
                    (player_id,),
                )
                if cur.fetchone() is None:
                    raise ShotRejected("player account does not exist")

                cur.execute(
                    """
                    INSERT INTO shot_commands
                        (player_id, command_id, world_id, amount, request_x, request_y)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (player_id, command_id) DO NOTHING
                    RETURNING command_id
                    """,
                    (player_id, command_uuid, self.world_id, amount, x, y),
                )
                inserted = cur.fetchone()

                if inserted is None:
                    # A concurrent duplicate waits on the unique key; after the
                    # first transaction commits, this reads its exact response.
                    cur.execute(
                        """
                        SELECT amount, request_x, request_y, world_id, result
                        FROM shot_commands
                        WHERE player_id=%s AND command_id=%s
                        """,
                        (player_id, command_uuid),
                    )
                    prior = cur.fetchone()
                    if not prior or prior[4] is None:
                        raise RuntimeError("Idempotency record has no completed result")
                    # A command UUID may replay only the exact original request.
                    # Reusing it with changed coordinates or amount is rejected.
                    if (int(prior[0]) != amount or float(prior[1]) != x or
                            float(prior[2]) != y or str(prior[3]) != self.world_id):
                        raise ShotRejected("command_id was already used for a different request")
                    return prior[4] if isinstance(prior[4], dict) else json.loads(prior[4])

                cur.execute(
                    """
                    SELECT a.balance, p.banned
                    FROM coin_accounts AS a
                    JOIN players AS p ON p.user_id = a.user_id
                    WHERE a.user_id=%s
                    FOR UPDATE OF a, p
                    """,
                    (player_id,),
                )
                account = cur.fetchone()
                if account is None:
                    result = {"ok": False, "error": "account_not_found", "charged": 0}
                    self._save_result(cur, player_id, command_uuid, result)
                    return result

                balance = int(account[0])
                if account[1]:
                    result = {
                        "ok": False,
                        "error": "player_banned",
                        "charged": 0,
                        "coins": balance,
                    }
                    self._save_result(cur, player_id, command_uuid, result)
                    return result
                if balance < amount:
                    result = {
                        "ok": False,
                        "error": "insufficient_virtual_coins",
                        "charged": 0,
                        "coins": balance,
                    }
                    self._save_result(cur, player_id, command_uuid, result)
                    return result

                # Select and lock the nearest fish inside its authoritative hit
                # radius. The row lock serializes competing claims; DELETE below
                # makes consumption exclusive.
                cur.execute(
                    """
                    SELECT fish_id, entity_type, reward
                    FROM world_fish
                    WHERE world_id=%s
                      AND POWER(LEAST(ABS(x-%s), 1-ABS(x-%s)), 2)
                        + POWER(LEAST(ABS(y-%s), 1-ABS(y-%s)), 2)
                        <= POWER(radius, 2)
                    ORDER BY
                        POWER(LEAST(ABS(x-%s), 1-ABS(x-%s)), 2)
                        + POWER(LEAST(ABS(y-%s), 1-ABS(y-%s)), 2),
                        spawned_at, fish_id
                    LIMIT 1
                    FOR UPDATE
                    """,
                    (self.world_id, x, x, y, y, x, x, y, y),
                )
                fish = cur.fetchone()
                entity_type = str(fish[1]) if fish else None
                reward = int(fish[2]) if fish else 0
                if fish and str(fish[1]) == "strong_scorpion":
                    # The spawned entity stores zero; the trusted shot amount
                    # determines the kill reward inside this transaction.
                    reward = amount * 300
                hit = fish is not None

                after_cost = balance - amount
                cur.execute(
                    """
                    INSERT INTO coin_ledger(user_id, delta, balance_after, reason, command_id)
                    VALUES (%s, %s, %s, 'shot_cost', %s)
                    """,
                    (player_id, -amount, after_cost, command_uuid),
                )
                new_balance = after_cost
                if fish:
                    cur.execute(
                        "DELETE FROM world_fish WHERE world_id=%s AND fish_id=%s RETURNING fish_id",
                        (self.world_id, fish[0]),
                    )
                    if cur.fetchone() is None:
                        raise RuntimeError("Locked fish disappeared before consumption")
                    if reward > 0:
                        new_balance += reward
                        cur.execute(
                            """
                            INSERT INTO coin_ledger(user_id, delta, balance_after, reason, command_id)
                            VALUES (%s, %s, %s, 'fish_reward', %s)
                            """,
                            (player_id, reward, new_balance, command_uuid),
                        )

                cur.execute(
                    """
                    UPDATE coin_accounts
                    SET balance=%s, updated_at=NOW()
                    WHERE user_id=%s
                    """,
                    (new_balance, player_id),
                )
                cur.execute(
                    "UPDATE game_worlds SET sequence=sequence+1, updated_at=NOW() WHERE world_id=%s RETURNING sequence",
                    (self.world_id,),
                )
                seq = cur.fetchone()
                if seq is None:
                    raise RuntimeError("Shared world is not initialized")

                result = {
                    "ok": True,
                    "hit": hit,
                    "amount": amount,
                    "reward": reward,
                    "entity_type": entity_type,
                    "coins": new_balance,
                    "world_id": self.world_id,
                    "sequence": int(seq[0]),
                    "fish_id": str(fish[0]) if fish else None,
                }
                # Persist the public world event in the same transaction as
                # fish consumption, ledger updates, balance, and sequence.
                cur.execute(
                    """
                    INSERT INTO world_event_outbox
                        (event_id, world_id, sequence, event_type, payload)
                    VALUES (%s, %s, %s, 'shot_resolved', %s::jsonb)
                    """,
                    (
                        str(uuid.uuid4()),
                        self.world_id,
                        int(seq[0]),
                        json.dumps(
                            {
                                "hit": hit,
                                "amount": amount,
                                "reward": reward,
                                "entity_type": entity_type,
                                "fish_id": str(fish[0]) if fish else None,
                            },
                            separators=(",", ":"),
                        ),
                    ),
                )
                self._save_result(cur, player_id, command_uuid, result)
                return result

    @staticmethod
    def _save_result(cur: Any, player_id: int, command_id: str, result: dict[str, Any]) -> None:
        cur.execute(
            """
            UPDATE shot_commands SET result=%s::jsonb
            WHERE player_id=%s AND command_id=%s
            """,
            (json.dumps(result, separators=(",", ":")), player_id, command_id),
        )
