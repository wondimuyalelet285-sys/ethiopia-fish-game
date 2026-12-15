"""Real Redis -> authenticated WebSocket gateway -> client integration test."""
import os
import unittest
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient

from realtime_gateway import install_world_websocket
from realtime_protocol import encode_world_event
from redis import Redis
from redis_world_broker import RedisWorldBroker

REDIS_URL = os.getenv("TEST_REDIS_URL")


@unittest.skipUnless(REDIS_URL, "TEST_REDIS_URL is not configured")
class RedisWebSocketGatewayIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.world = "ws-e2e-" + uuid.uuid4().hex
        self.redis = Redis.from_url(REDIS_URL, decode_responses=False)
        self.redis.ping()
        self.broker = RedisWorldBroker(
            __import__("redis.asyncio", fromlist=["Redis"]).Redis.from_url(
                REDIS_URL, decode_responses=False
            )
        )
        self.app = FastAPI()
        install_world_websocket(
            self.app,
            broker=self.broker,
            snapshot_loader=lambda: {
                "world_id": self.world,
                "sequence": 7,
                "fish": [{"id": "fish-1", "x": 0.2, "y": 0.4}],
            },
            verify_init_data=lambda value: {"id": 12345},
            player_is_banned=lambda user_id: False,
            world_id=self.world,
            allowed_origins={"https://game.example"},
        )
        self.client = TestClient(self.app)

    def tearDown(self):
        self.redis.close()
        # The async broker client is closed by the gateway's listener cleanup.
        self.client.close()

    def test_real_redis_event_reaches_authenticated_websocket_client(self):
        with self.client.websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as websocket:
            websocket.send_text(
                '{"type":"auth","init_data":"valid-test-init-data"}'
            )
            snapshot = websocket.receive_json()
            self.assertEqual(snapshot["type"], "snapshot")
            self.assertEqual(snapshot["sequence"], 7)
            self.assertEqual(snapshot["payload"]["fish"][0]["id"], "fish-1")

            raw = encode_world_event(
                self.world, 8, "shot_resolved",
                {"hit": True, "amount": 2, "reward": 5, "fish_id": "fish-1"},
            )
            published = self.redis.publish(
                "ethiopia-fish:world:" + self.world, raw
            )
            self.assertGreaterEqual(published, 1)

            event = websocket.receive_json()
            self.assertEqual(event["world_id"], self.world)
            self.assertEqual(event["sequence"], 8)
            self.assertEqual(event["type"], "shot_resolved")
            self.assertEqual(event["payload"]["reward"], 5)


if __name__ == "__main__":
    unittest.main()
