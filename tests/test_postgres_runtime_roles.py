"""Effective privilege checks for the PostgreSQL staging group roles.

Run after migrations 001 through 004 against a disposable PostgreSQL DB.
The CI connection is a superuser so it can SET ROLE without provisioning
login credentials. Production operators must additionally test real logins.
"""
from __future__ import annotations

import os
import unittest

import psycopg


DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
ROLES = {
    "fish_player_runtime": {
        "allow": {
            "players": ("SELECT",),
            "coin_accounts": ("SELECT",),
        },
        "column_allow": {
            "players": {"user_id": ("INSERT",), "username": ("INSERT", "UPDATE")},
            "coin_accounts": {"user_id": ("INSERT",)},
        },
        "deny": {
            "players": ("DELETE",),
            "coin_accounts": ("UPDATE", "DELETE"),
            "coin_ledger": ("SELECT", "INSERT", "UPDATE", "DELETE"),
            "world_fish": ("INSERT", "UPDATE", "DELETE"),
        },
    },
    "fish_web_runtime": {
        "allow": {
            "players": ("SELECT",),
            "game_worlds": ("SELECT",),
            "world_fish": ("SELECT",),
        },
        "deny": {
            "players": ("INSERT", "UPDATE", "DELETE"),
            "coin_accounts": ("SELECT", "INSERT", "UPDATE"),
            "coin_ledger": ("SELECT", "INSERT", "UPDATE", "DELETE"),
            "world_event_outbox": ("SELECT", "INSERT", "UPDATE", "DELETE"),
        },
    },
    "fish_world_tick_runtime": {
        "allow": {
            "game_worlds": ("SELECT", "UPDATE"),
            "world_fish": ("SELECT", "INSERT", "UPDATE", "DELETE"),
            "world_event_outbox": ("INSERT",),
        },
        "deny": {
            "players": ("SELECT", "UPDATE"),
            "coin_accounts": ("SELECT", "UPDATE"),
            "coin_ledger": ("SELECT", "INSERT", "UPDATE", "DELETE"),
            "shot_commands": ("SELECT", "INSERT", "UPDATE"),
            "world_event_outbox": ("SELECT", "UPDATE", "DELETE"),
        },
    },
    "fish_outbox_runtime": {
        "allow": {"world_event_outbox": ("SELECT", "UPDATE")},
        "deny": {
            "players": ("SELECT", "UPDATE"),
            "game_worlds": ("SELECT", "UPDATE"),
            "world_fish": ("SELECT", "UPDATE"),
            "coin_ledger": ("SELECT", "INSERT", "UPDATE", "DELETE"),
            "world_event_outbox": ("INSERT", "DELETE"),
        },
    },
    "fish_shot_runtime": {
        "allow": {
            "players": ("SELECT",),
            "coin_accounts": ("SELECT", "UPDATE"),
            "game_worlds": ("SELECT", "UPDATE"),
            "world_fish": ("SELECT", "DELETE"),
            "shot_commands": ("SELECT", "INSERT", "UPDATE"),
            "coin_ledger": ("INSERT",),
            "world_event_outbox": ("INSERT",),
        },
        "deny": {
            "players": ("INSERT", "UPDATE", "DELETE"),
            "coin_accounts": ("INSERT", "DELETE"),
            "coin_ledger": ("UPDATE", "DELETE", "TRUNCATE"),
            "world_fish": ("INSERT", "UPDATE"),
            "shot_commands": ("DELETE",),
            "world_event_outbox": ("SELECT", "UPDATE", "DELETE"),
        },
    },
}


@unittest.skipUnless(DATABASE_URL, "TEST_DATABASE_URL is required")
class PostgresRuntimeRolePrivilegeTests(unittest.TestCase):
    def test_each_group_role_has_only_its_documented_table_privileges(self):
        with psycopg.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                for role, policy in ROLES.items():
                    cur.execute(f'SET LOCAL ROLE "{role}"')
                    for table, privileges in policy["allow"].items():
                        for privilege in privileges:
                            cur.execute(
                                "SELECT has_table_privilege(current_user, %s, %s)",
                                (table, privilege),
                            )
                            self.assertTrue(
                                cur.fetchone()[0],
                                f"{role} should have {privilege} on {table}",
                            )
                    for table, columns in policy.get("column_allow", {}).items():
                        for column, privileges in columns.items():
                            for privilege in privileges:
                                cur.execute(
                                    "SELECT has_column_privilege(current_user, %s, %s, %s)",
                                    (table, column, privilege),
                                )
                                self.assertTrue(
                                    cur.fetchone()[0],
                                    f"{role} should have {privilege} on {table}.{column}",
                                )
                    for table, privileges in policy["deny"].items():
                        for privilege in privileges:
                            cur.execute(
                                "SELECT has_table_privilege(current_user, %s, %s)",
                                (table, privilege),
                            )
                            self.assertFalse(
                                cur.fetchone()[0],
                                f"{role} must not have {privilege} on {table}",
                            )
                    cur.execute("RESET ROLE")

    def test_runtime_group_roles_are_not_login_or_superuser_roles(self):
        with psycopg.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                for role in ROLES:
                    cur.execute(
                        "SELECT rolcanlogin, rolsuper FROM pg_roles WHERE rolname = %s",
                        (role,),
                    )
                    row = cur.fetchone()
                    self.assertIsNotNone(row, f"missing role {role}")
                    self.assertEqual(row, (False, False), role)


if __name__ == "__main__":
    unittest.main()
