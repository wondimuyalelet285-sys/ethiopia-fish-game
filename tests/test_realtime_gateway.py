import unittest

from realtime_gateway import GatewayRejected, parse_auth_message


class RealtimeGatewayAuthTests(unittest.TestCase):
    def test_accepts_expected_auth_frame(self):
        self.assertEqual(
            parse_auth_message('{"type":"auth","init_data":"signed-data"}'),
            "signed-data",
        )

    def test_rejects_extra_fields_and_wrong_type(self):
        for raw in (
            '{"type":"auth","init_data":"x","user_id":123}',
            '{"type":"ping"}',
            '[]',
            'not-json',
        ):
            with self.subTest(raw=raw), self.assertRaises(GatewayRejected):
                parse_auth_message(raw)

    def test_rejects_empty_and_oversized_auth_data(self):
        for raw in (
            '{"type":"auth","init_data":""}',
            '{"type":"auth","init_data":"' + ("x" * 9000) + '"}',
        ):
            with self.subTest(size=len(raw)), self.assertRaises(GatewayRejected):
                parse_auth_message(raw)


if __name__ == "__main__":
    unittest.main()
