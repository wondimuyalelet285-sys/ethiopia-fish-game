"""Effective privilege checks for the PostgreSQL staging group roles.

Run after migrations 001 through 008 against a disposable PostgreSQL DB.
The CI connection is a superuser so it can SET ROLE without provisioning
login credentials. Production operators must additionally test real logins.
"""
from __future__ import annotations

import os
import unittest

import psycopg


DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
ROLES = {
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
            "players": ("SELECT", "INSERT"),
            "coin_accounts": ("SELECT", "INSERT", "UPDATE"),
            "game_worlds": ("SELECT", "UPDATE"),
            "world_fish": ("SELECT", "DELETE"),
            "shot_commands": ("SELECT", "INSERT", "UPDATE"),
            "coin_ledger": ("INSERT",),
            "world_event_outbox": ("INSERT",),
        },
        "deny": {
            "players": ("UPDATE", "DELETE"),
            "coin_accounts": ("DELETE",),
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

    def test_runtime_roles_have_no_undocumented_table_privileges(self):
        tables = (
            "players", "coin_accounts", "coin_ledger", "game_worlds",
            "world_fish", "shot_commands", "world_event_outbox",
        )
        privileges = (
            "SELECT", "INSERT", "UPDATE", "DELETE",
            "TRUNCATE", "REFERENCES", "TRIGGER",
        )
        with psycopg.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                for role, policy in ROLES.items():
                    allowed = {
                        (table, privilege)
                        for table, grants in policy["allow"].items()
                        for privilege in grants
                    }
                    cur.execute(f'SET LOCAL ROLE "{role}"')
                    for table in tables:
                        for privilege in privileges:
                            cur.execute(
                                "SELECT has_table_privilege(current_user, %s, %s)",
                                (table, privilege),
                            )
                            actual = cur.fetchone()[0]
                            expected = (table, privilege) in allowed
                            self.assertEqual(
                                actual,
                                expected,
                                f"{role} unexpected privilege state: "
                                f"{privilege} on {table}",
                            )
                    cur.execute("RESET ROLE")

    def test_runtime_group_roles_are_not_login_or_superuser_roles(self):
        with psycopg.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                for role in ROLES:
                    cur.execute(
                        """
                        SELECT rolcanlogin, rolsuper, rolcreatedb,
                               rolcreaterole, rolreplication, rolbypassrls
                        FROM pg_roles WHERE rolname = %s
                        """
                        ,
                        (role,),
                    )
                    row = cur.fetchone()
                    self.assertIsNotNone(row, f"missing role {role}")
                    self.assertEqual(row, (False, False, False, False, False, False), role)

    def test_no_runtime_role_can_truncate_runtime_tables(self):
        tables = (
            "players", "coin_accounts", "coin_ledger", "game_worlds",
            "world_fish", "shot_commands", "world_event_outbox",
        )
        with psycopg.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                for role in ROLES:
                    cur.execute(f'SET LOCAL ROLE "{role}"')
                    for table in tables:
                        cur.execute(
                            "SELECT has_table_privilege(current_user, %s, 'TRUNCATE')",
                            (table,),
                        )
                        self.assertFalse(
                            cur.fetchone()[0],
                            f"{role} must not be able to TRUNCATE {table}",
                        )
                    cur.execute("RESET ROLE")

    def test_runtime_roles_have_only_required_identity_sequence_usage(self):
        expected = {
            "fish_web_runtime": set(),
            "fish_world_tick_runtime": {"world_event_outbox_outbox_id_seq"},
            "fish_outbox_runtime": set(),
            "fish_shot_runtime": {
                "coin_ledger_ledger_id_seq",
                "world_event_outbox_outbox_id_seq",
            },
        }
        sequences = (
            "coin_ledger_ledger_id_seq",
            "world_event_outbox_outbox_id_seq",
        )
        with psycopg.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                for role, allowed in expected.items():
                    cur.execute(f'SET LOCAL ROLE "{role}"')
                    for sequence in sequences:
                        cur.execute(
                            "SELECT has_sequence_privilege(current_user, %s, 'USAGE')",
                            (sequence,),
                        )
                        self.assertEqual(
                            cur.fetchone()[0],
                            sequence in allowed,
                            f"{role} sequence USAGE policy mismatch for {sequence}",
                        )
                        for privilege in ("SELECT", "UPDATE"):
                            cur.execute(
                                "SELECT has_sequence_privilege(current_user, %s, %s)",
                                (sequence, privilege),
                            )
                            self.assertFalse(
                                cur.fetchone()[0],
                                f"{role} must not have sequence {privilege} on {sequence}",
                            )
                    cur.execute("RESET ROLE")

    def test_runtime_tables_have_no_public_grants(self):
        tables = (
            "players", "coin_accounts", "coin_ledger", "game_worlds",
            "world_fish", "shot_commands", "world_event_outbox",
        )
        with psycopg.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT table_name, privilege_type
                    FROM information_schema.table_privileges
                    WHERE grantee = 'PUBLIC'
                      AND table_schema = 'public'
                      AND table_name = ANY(%s)
                    """,
                    (list(tables),),
                )
                self.assertEqual(cur.fetchall(), [], "runtime tables must not grant privileges to PUBLIC")

    def test_runtime_sequences_have_no_public_grants(self):
        sequences = (
            "coin_ledger_ledger_id_seq",
            "world_event_outbox_outbox_id_seq",
        )
        with psycopg.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT relation.relname, acl.privilege_type
                    FROM pg_class AS relation
                    JOIN pg_namespace AS namespace
                      ON namespace.oid = relation.relnamespace
                    CROSS JOIN LATERAL aclexplode(
                        COALESCE(relation.relacl, acldefault('S', relation.relowner))
                    ) AS acl
                    WHERE namespace.nspname = 'public'
                      AND relation.relkind = 'S'
                      AND relation.relname = ANY(%s)
                      AND acl.grantee = 0
                    """,
                    (list(sequences),),
                )
                self.assertEqual(
                    cur.fetchall(),
                    [],
                    "runtime identity sequences must not grant privileges to PUBLIC",
                )

    def test_runtime_roles_cannot_create_objects_in_public_schema(self):
        with psycopg.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                for role in ROLES:
                    cur.execute(f'SET LOCAL ROLE "{role}"')
                    cur.execute(
                        "SELECT has_schema_privilege(current_user, 'public', 'USAGE')"
                    )
                    self.assertTrue(
                        cur.fetchone()[0],
                        f"{role} must have USAGE on public schema",
                    )
                    cur.execute(
                        "SELECT has_schema_privilege(current_user, 'public', 'CREATE')"
                    )
                    self.assertFalse(
                        cur.fetchone()[0],
                        f"{role} must not be able to create objects in public schema",
                    )
                    cur.execute("RESET ROLE")
                cur.execute(
                    """
                    SELECT acl.privilege_type
                    FROM pg_namespace AS namespace
                    CROSS JOIN LATERAL aclexplode(
                        COALESCE(namespace.nspacl, acldefault('n', namespace.nspowner))
                    ) AS acl
                    WHERE namespace.nspname = 'public'
                      AND acl.grantee = 0
                      AND acl.privilege_type = 'CREATE'
                    """
                )
                self.assertEqual(
                    cur.fetchall(),
                    [],
                    "PUBLIC must not be able to create objects in public schema",
                )


if __name__ == "__main__":
    unittest.main()
