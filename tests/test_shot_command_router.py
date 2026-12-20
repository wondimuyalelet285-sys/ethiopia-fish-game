import unittest
import uuid
from unittest.mock import Mock

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from shot_command_router import create_shot_command_router


class FakePool:
    def connection(self):
        raise AssertionError("fake service must not open a database connection")


class FakeService:
    def __init__(self, _connect):
        self.ensure_calls = []
        self.shot_calls = []

    def ensure_player_account(self, player_id, username=""):
        self.ensure_calls.append((player_id, username))
        return {"ok": True, "coins": 500, "banned": False}

    def fire(self, player_id, command_id, x, y, amount):
        self.shot_calls.append((player_id, command_id, x, y, amount))
        return {"ok": True, "hit": False, "coins": 495, "amount": amount}


class ShotCommandRouterTests(unittest.TestCase):
    def setUp(self):
        self.service = FakeService(None)
        self.verifier = Mock(return_value={"id": 777, "username": "test_fisher"})
        self.app = FastAPI()
        self.app.include_router(create_shot_command_router(
            pool=FakePool(),
            verify_init_data=self.verifier,
            allowed_origins=("https://fish-staging.example.test",),
            service_factory=lambda connect: self.service,
        ))

        @self.app.middleware("http")
        async def private_api_no_store(request: Request, call_next):
            response = await call_next(request)
            if request.url.path in {"/api/balance", "/api/shoot"}:
                response.headers["Cache-Control"] = "no-store, private"
                response.headers["Pragma"] = "no-cache"
            return response

        self.client = TestClient(self.app)
        self.headers = {
            "Origin": "https://fish-staging.example.test",
            "X-Telegram-Init-Data": "signed-init-data",
        }

    def test_balance_uses_verified_telegram_identity(self):
        response = self.client.get("/api/balance", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"ok": True, "coins": 500, "banned": False})
        self.assertEqual(self.service.ensure_calls, [(777, "test_fisher")])
        self.assertEqual(response.headers["cache-control"], "no-store, private")

    def test_shoot_uses_verified_identity_and_validated_command(self):
        command_id = str(uuid.uuid4())
        response = self.client.post("/api/shoot", json={
            "command_id": command_id, "x": 0.25, "y": 0.75, "amount": 5,
        }, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["coins"], 495)
        self.assertEqual(self.service.shot_calls, [(777, command_id, 0.25, 0.75, 5)])
        self.assertEqual(response.headers["cache-control"], "no-store, private")

    def test_rejects_untrusted_origin_before_authentication(self):
        response = self.client.get("/api/balance", headers={
            **self.headers, "Origin": "https://attacker.example.test",
        })
        self.assertEqual(response.status_code, 403)
        self.verifier.assert_not_called()

    def test_rejects_missing_telegram_init_data(self):
        response = self.client.get("/api/balance", headers={
            "Origin": "https://fish-staging.example.test",
        })
        self.assertEqual(response.status_code, 401)
        self.verifier.assert_not_called()

    def test_rejects_invalid_amount(self):
        response = self.client.post("/api/shoot", json={
            "command_id": str(uuid.uuid4()), "x": 0.25, "y": 0.75, "amount": 51,
        }, headers=self.headers)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.service.shot_calls, [])

    def test_router_does_not_accept_client_supplied_player_id(self):
        response = self.client.post("/api/shoot", json={
            "command_id": str(uuid.uuid4()), "x": 0.25, "y": 0.75,
            "amount": 5, "player_id": 123,
        }, headers=self.headers)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.service.shot_calls, [])


if __name__ == "__main__":
    unittest.main()
