import hashlib
import hmac
import json
import unittest
from urllib.parse import urlencode

from staging_telegram_auth import TelegramInitDataError, verify_telegram_init_data


TOKEN = "123456:staging-test-token"


def signed_init_data(user=None, auth_date=1_800_000_000, token=TOKEN):
    fields = {
        "auth_date": str(auth_date),
        "query_id": "AAE-test-query",
        "user": json.dumps(user or {"id": 987654, "first_name": "Test"}, separators=(",", ":")),
    }
    check = "\\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


class TelegramInitDataTests(unittest.TestCase):
    def test_accepts_valid_signature_and_returns_verified_user(self):
        raw = signed_init_data()
        self.assertEqual(
            verify_telegram_init_data(raw, TOKEN, now=1_800_000_030),
            {"id": 987654, "first_name": "Test"},
        )

    def test_rejects_tampered_user(self):
        raw = signed_init_data().replace("987654", "987655")
        with self.assertRaises(TelegramInitDataError):
            verify_telegram_init_data(raw, TOKEN, now=1_800_000_030)

    def test_rejects_wrong_bot_token(self):
        with self.assertRaises(TelegramInitDataError):
            verify_telegram_init_data(signed_init_data(), "wrong-token", now=1_800_000_030)

    def test_rejects_expired_and_future_auth_dates(self):
        with self.assertRaisesRegex(TelegramInitDataError, "expired or from the future"):
            verify_telegram_init_data(signed_init_data(auth_date=1_700_000_000), TOKEN, now=1_800_000_000)
        with self.assertRaisesRegex(TelegramInitDataError, "expired or from the future"):
            verify_telegram_init_data(signed_init_data(auth_date=1_800_000_100), TOKEN, now=1_800_000_000)

    def test_rejects_duplicate_fields(self):
        raw = signed_init_data() + "&auth_date=1800000000"
        with self.assertRaisesRegex(TelegramInitDataError, "duplicate"):
            verify_telegram_init_data(raw, TOKEN, now=1_800_000_030)

    def test_rejects_invalid_user_identity(self):
        raw = signed_init_data(user={"id": True})
        with self.assertRaisesRegex(TelegramInitDataError, "identity"):
            verify_telegram_init_data(raw, TOKEN, now=1_800_000_030)

    def test_rejects_missing_or_malformed_signature(self):
        with self.assertRaises(TelegramInitDataError):
            verify_telegram_init_data("auth_date=1800000000", TOKEN, now=1_800_000_030)
        with self.assertRaises(TelegramInitDataError):
            verify_telegram_init_data("auth_date=1800000000&hash=xyz", TOKEN, now=1_800_000_030)


if __name__ == "__main__":
    unittest.main()
