import unittest

from scripts.reconcile_sqlite_postgres import reconcile_player_streams


def target(user_id, username, banned, created, balance, *, account_id="self",
           ledger_count=None, opening_count=None, opening_delta=None,
           opening_after=None, other=0):
    if ledger_count is None:
        ledger_count = 1 if balance > 0 else 0
    if opening_count is None:
        opening_count = 1 if balance > 0 else 0
    if opening_delta is None:
        opening_delta = balance if balance > 0 else 0
    if opening_after is None:
        opening_after = balance if balance > 0 else 0
    return (
        user_id, username, bool(banned), created,
        user_id if account_id == "self" else account_id, balance,
        ledger_count, opening_count, opening_delta, opening_after, other,
    )


class SQLitePostgresReconciliationTests(unittest.TestCase):
    def test_matching_positive_and_zero_balance_accounts(self):
        source = [
            (10, "alpha", 500, 0, 1700000000),
            (11, "beta", 0, 1, 1700000001),
        ]
        target_rows = [
            target(10, "alpha", 0, 1700000000, 500),
            target(11, "beta", 1, 1700000001, 0),
        ]
        self.assertEqual(
            reconcile_player_streams(source, target_rows),
            {
                "ok": True,
                "players_compared": 2,
                "missing_target_players": 0,
                "extra_target_players": 0,
                "mismatched_players": 0,
                "orphan_coin_accounts": 0,
                "migration_writes_performed": 0,
            },
        )

    def test_detects_missing_and_extra_players(self):
        source = [(10, "alpha", 5, 0, 1700000000)]
        target_rows = [
            target(9, "extra", 1, 1700000000, 0),
            target(10, "alpha", 0, 1700000000, 5),
        ]
        report = reconcile_player_streams(source, target_rows)
        self.assertFalse(report["ok"])
        self.assertEqual(report["extra_target_players"], 1)

        report = reconcile_player_streams(source, [])
        self.assertEqual(report["missing_target_players"], 1)

    def test_detects_player_balance_and_identity_mismatch(self):
        source = [(10, "alpha", 500, 0, 1700000000)]
        changed = [target(10, "wrong", 0, 1700000000, 499)]
        report = reconcile_player_streams(source, changed)
        self.assertFalse(report["ok"])
        self.assertEqual(report["mismatched_players"], 1)

    def test_requires_exact_opening_ledger_policy(self):
        source = [(10, "alpha", 500, 0, 1700000000)]
        bad_ledger = [target(
            10, "alpha", 0, 1700000000, 500,
            ledger_count=2, opening_count=1, opening_delta=500,
            opening_after=500, other=1,
        )]
        report = reconcile_player_streams(source, bad_ledger)
        self.assertFalse(report["ok"])
        self.assertEqual(report["mismatched_players"], 1)

    def test_detects_missing_account_for_existing_player(self):
        source = [(10, "alpha", 500, 0, 1700000000)]
        rows = [target(10, "alpha", 0, 1700000000, 500, account_id=None)]
        report = reconcile_player_streams(source, rows)
        self.assertFalse(report["ok"])
        self.assertEqual(report["mismatched_players"], 1)

    def test_zero_balance_must_not_have_ledger_rows(self):
        source = [(10, "alpha", 0, 0, 1700000000)]
        rows = [target(
            10, "alpha", 0, 1700000000, 0,
            ledger_count=1, opening_count=0, other=1,
        )]
        report = reconcile_player_streams(source, rows)
        self.assertFalse(report["ok"])
        self.assertEqual(report["mismatched_players"], 1)

    def test_detects_timestamp_mismatch(self):
        source = [(10, "alpha", 500, 0, 1700000000)]
        rows = [target(10, "alpha", 0, 1700000001, 500)]
        report = reconcile_player_streams(source, rows)
        self.assertFalse(report["ok"])
        self.assertEqual(report["mismatched_players"], 1)

    def test_requires_exactly_one_opening_ledger_row(self):
        source = [(10, "alpha", 500, 0, 1700000000)]
        rows = [target(
            10, "alpha", 0, 1700000000, 500,
            ledger_count=2, opening_count=2, opening_delta=1000,
            opening_after=500,
        )]
        report = reconcile_player_streams(source, rows)
        self.assertFalse(report["ok"])
        self.assertEqual(report["mismatched_players"], 1)

    def test_detects_orphan_accounts(self):
        report = reconcile_player_streams([], [], orphan_account_count=1)
        self.assertFalse(report["ok"])
        self.assertEqual(report["orphan_coin_accounts"], 1)


if __name__ == "__main__":
    unittest.main()
