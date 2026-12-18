import unittest

from scripts.import_sqlite_to_postgres import import_rows


class RecordingCursor:
    def __init__(self):
        self.calls = []

    def executemany(self, sql, rows):
        self.calls.append((sql, list(rows)))


class SQLitePostgresImportTests(unittest.TestCase):
    def test_imports_exact_accounts_and_only_positive_opening_entries(self):
        cursor = RecordingCursor()
        imported, positive = import_rows(
            [
                (10, "alpha", 500, 0, 1700000000),
                (11, "beta", 0, 1, 1700000001),
                (12, "gamma", 80, 0, 1700000002),
            ],
            cursor,
            batch_size=2,
        )
        self.assertEqual(imported, 3)
        self.assertEqual(positive, 2)
        self.assertEqual(len(cursor.calls), 6)
        player_sql, player_rows = cursor.calls[0]
        self.assertIn("to_timestamp", player_sql)
        self.assertEqual(
            player_rows,
            [(10, "alpha", False, 1700000000),
             (11, "beta", True, 1700000001)],
        )
        self.assertEqual(
            cursor.calls[1][1],
            [(10, 500), (11, 0)],
        )
        self.assertEqual(
            cursor.calls[2][1],
            [(10, 500, 500)],
        )
        self.assertEqual(
            cursor.calls[5][1],
            [(12, 80, 80)],
        )

    def test_zero_balance_import_creates_no_opening_ledger_insert(self):
        cursor = RecordingCursor()
        imported, positive = import_rows(
            [(11, "beta", 0, 0, 1700000001)],
            cursor,
        )
        self.assertEqual((imported, positive), (1, 0))
        self.assertEqual(len(cursor.calls), 2)
        self.assertIn("coin_accounts", cursor.calls[1][0])


if __name__ == "__main__":
    unittest.main()
