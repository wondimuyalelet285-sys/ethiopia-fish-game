import unittest
from unittest.mock import Mock, patch

from redis.exceptions import AuthenticationError

from redis_acl_smoke import (
    CHANNEL,
    check_wrong_password_is_rejected,
    must_be_denied,
    subscribe_and_confirm,
)


class RedisAclSmokeUnitTests(unittest.TestCase):
    def test_subscribe_waits_for_server_confirmation(self):
        pubsub = Mock()
        pubsub.get_message.return_value = {"type": "subscribe", "channel": CHANNEL, "data": 1}

        result = subscribe_and_confirm(pubsub)

        pubsub.subscribe.assert_called_once_with(CHANNEL)
        pubsub.get_message.assert_called_once_with(timeout=2)
        self.assertEqual(result["type"], "subscribe")

    def test_subscribe_rejects_missing_confirmation(self):
        pubsub = Mock()
        pubsub.get_message.return_value = None

        with self.assertRaisesRegex(AssertionError, "confirmation"):
            subscribe_and_confirm(pubsub)

    def test_denied_operation_requires_redis_response_error(self):
        from redis.exceptions import ResponseError

        def denied():
            raise ResponseError("NOPERM")

        must_be_denied("forbidden command", denied)

    def test_unexpectedly_allowed_operation_fails(self):
        with self.assertRaisesRegex(AssertionError, "unexpectedly allowed"):
            must_be_denied("forbidden command", lambda: None)

    @patch("redis_acl_smoke.Redis.from_url")
    def test_wrong_password_check_requires_authentication_failure(self, from_url):
        client = Mock()
        client.ping.side_effect = AuthenticationError("invalid password")
        from_url.return_value = client

        check_wrong_password_is_rejected("rediss://web:secret@cache.example.test:6379/0")

        client.ping.assert_called_once_with()
        client.close.assert_called_once_with()
        self.assertEqual(from_url.call_args.kwargs["password"], "intentionally-invalid-staging-password")

    @patch("redis_acl_smoke.Redis.from_url")
    def test_wrong_password_check_fails_if_authentication_succeeds(self, from_url):
        client = Mock()
        client.ping.return_value = True
        from_url.return_value = client

        with self.assertRaisesRegex(AssertionError, "wrong-password authentication unexpectedly succeeded"):
            check_wrong_password_is_rejected("rediss://web:secret@cache.example.test:6379/0")
        client.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
