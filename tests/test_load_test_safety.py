"""Static safety checks for the opt-in k6 WebSocket load harness."""
from pathlib import Path
import unittest


class LoadTestSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script = Path("tests/load/websocket_connections.js").read_text(
            encoding="utf-8"
        )

    def test_requires_tls_websocket_and_https_origin(self):
        self.assertIn("wsUrl.startsWith('wss://')", self.script)
        self.assertIn("origin.startsWith('https://')", self.script)

    def test_explicitly_blocks_the_live_render_demo(self):
        self.assertIn("ethiopia-fish-game.onrender.com", self.script)
        self.assertIn("The live Render demo is forbidden", self.script)
        self.assertIn("targetsLiveRender(wsUrl)", self.script)
        self.assertIn("targetsLiveRender(origin)", self.script)
        self.assertIn("value.indexOf('://')", self.script)
        self.assertIn("split(/[/?#]/, 1)", self.script)
        self.assertIn("authority.split('@').pop().split(':')[0]", self.script)
        self.assertIn("hostname.endsWith", self.script)
        self.assertIn("auth_failures: ['count==0']", self.script)

    def test_requires_enough_unique_init_data_rows(self):
        self.assertIn("new Set(rows).size !== rows.length", self.script)
        self.assertIn("targetVUs > initDataRows.length", self.script)

    def test_uses_each_vus_auth_payload_once(self):
        self.assertIn("initDataRows[__VU - 1]", self.script)
        self.assertIn("sleep(24 * 60 * 60)", self.script)


if __name__ == "__main__":
    unittest.main()
