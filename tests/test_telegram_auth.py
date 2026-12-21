import hashlib
import hmac
import json
import unittest
from urllib.parse import urlencode

from telegram_auth import TelegramAuthError, verify_init_data


TOKEN = "123456:TEST_TOKEN"


def signed_data(user_id=12345, auth_date=1700000000):
    values = {
        "auth_date": str(auth_date),
        "user": json.dumps({"id": user_id, "username": "fish_player"}, separators=(",", ":")),
        "query_id": "AAExample",
    }
    check = "\n".join(f"{k}={v}" for k, v in sorted(values.items()))
    secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    values["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


class TelegramAuthTests(unittest.TestCase):
    def test_valid_data_returns_verified_identity(self):
        result = verify_init_data(signed_data(), TOKEN, now=1700000010)
        self.assertEqual(result["user_id"], 12345)
        self.assertEqual(result["username"], "fish_player")

    def test_tampered_user_is_rejected(self):
        data = signed_data().replace("fish_player", "attacker")
        with self.assertRaises(TelegramAuthError):
            verify_init_data(data, TOKEN, now=1700000010)

    def test_expired_data_is_rejected(self):
        with self.assertRaises(TelegramAuthError):
            verify_init_data(signed_data(), TOKEN, now=1700005000)

    def test_future_data_is_rejected(self):
        with self.assertRaises(TelegramAuthError):
            verify_init_data(signed_data(auth_date=1700001000), TOKEN, now=1700000000)

    def test_duplicate_fields_are_rejected(self):
        with self.assertRaises(TelegramAuthError):
            verify_init_data(signed_data() + "&auth_date=1700000000", TOKEN, now=1700000010)


if __name__ == "__main__":
    unittest.main()
