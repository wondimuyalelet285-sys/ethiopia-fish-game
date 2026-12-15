import unittest
from unittest.mock import Mock

from redis.exceptions import ResponseError

from tests.redis_acl_smoke import CHANNEL, must_be_denied, subscribe_and_confirm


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
        def denied():
            raise ResponseError("NOPERM")

        must_be_denied("forbidden command", denied)

    def test_unexpectedly_allowed_operation_fails(self):
        with self.assertRaisesRegex(AssertionError, "unexpectedly allowed"):
            must_be_denied("forbidden command", lambda: None)


if __name__ == "__main__":
    unittest.main()
