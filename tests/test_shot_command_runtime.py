import asyncio
import threading
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

from fastapi.testclient import TestClient

from shot_command_runtime import _run_bounded_database_call, create_shot_command_app


class FakePool:
    def __init__(self):
        self.opened = False
        self.closed = False

    def open(self, wait=True):
        self.opened = True

    def close(self):
        self.closed = True

    def connection(self):
        raise AssertionError("test service must not open a database connection")


class FakeShotService:
    def __init__(self, connect):
        self.connect = connect
        self.calls = []
        self.balance_calls = []
        self.ensure_calls = []
        self.ensure_error = None
        self.ensure_result = {"ok": True, "coins": 100, "banned": False, "welcome_granted": False}
        self.balance_result = {"ok": True, "coins": 100, "banned": False}

    def ensure_player_account(self, player_id, username="", welcome_coins=500):
        self.ensure_calls.append((player_id, username, welcome_coins))
        if self.ensure_error is not None:
            raise self.ensure_error
        return self.ensure_result

    def get_balance(self, player_id):
        self.balance_calls.append(player_id)
        return self.balance_result

    def fire(self, player_id, command_id, x, y, amount):
        self.calls.append((player_id, command_id, x, y, amount))
        return {"ok": True, "hit": False, "coins": 95, "amount": amount}


class BoundedDatabaseCallTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_request_keeps_slot_until_database_thread_finishes(self):
        started = threading.Event()
        finish = threading.Event()
        slots = asyncio.Semaphore(1)
        await slots.acquire()

        def slow_database_operation():
            started.set()
            finish.wait(3)
            return "done"

        request = asyncio.create_task(
            _run_bounded_database_call(slots, slow_database_operation)
        )
        self.assertTrue(await asyncio.to_thread(started.wait, 2))
        request.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await request

        with self.assertRaises(asyncio.TimeoutError):
            await asyncio.wait_for(slots.acquire(), timeout=0.05)

        finish.set()
        await asyncio.wait_for(slots.acquire(), timeout=2)
        slots.release()

    async def test_database_exception_releases_slot_and_propagates(self):
        slots = asyncio.Semaphore(1)
        await slots.acquire()

        def failing_database_operation():
            raise ValueError("database failure")

        with self.assertRaisesRegex(ValueError, "database failure"):
            await _run_bounded_database_call(slots, failing_database_operation)

        await asyncio.wait_for(slots.acquire(), timeout=1)
        slots.release()


class ShotCommandRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.pool = FakePool()
        self.service = FakeShotService(None)
        self.verifier = Mock(return_value={"id": 777, "first_name": "Player", "username": "fish_player"})
        self.app = create_shot_command_app(
            pool=self.pool,
            verify_init_data=self.verifier,
            allowed_origins=("https://fish-staging.example.test",),
            service_factory=lambda connect: self.service,
        )
        self.client_context = TestClient(self.app)
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)

    def post_shot(self, **overrides):
        body = {
            "command_id": str(uuid.uuid4()),
            "x": 0.4,
            "y": 0.6,
            "amount": 5,
        }
        body.update(overrides)
        return self.client.post(
            "/api/shoot",
            json=body,
            headers={
                "Origin": "https://fish-staging.example.test",
                "X-Telegram-Init-Data": "signed-telegram-init-data",
            },
        )

    def test_health_is_live_and_readiness_fails_closed_when_database_is_unavailable(self):
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        response = self.client.get("/readyz")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"], "staging_dependencies_unavailable")
        self.assertNotIn("database", response.text.lower())

    def test_lifespan_opens_and_closes_pool(self):
        self.assertTrue(self.pool.opened)
        self.assertFalse(self.pool.closed)

    def test_authentication_checks_are_bounded_until_worker_finishes(self):
        started = threading.Event()
        release = threading.Event()

        def slow_verifier(_init_data):
            started.set()
            release.wait(3)
            return {"id": 777}

        pool = FakePool()
        service = FakeShotService(None)
        app = create_shot_command_app(
            pool=pool,
            verify_init_data=slow_verifier,
            allowed_origins=("https://fish-staging.example.test",),
            service_factory=lambda connect: service,
            max_auth_checks=1,
        )
        with TestClient(app) as client:
            headers = {
                "Origin": "https://fish-staging.example.test",
                "X-Telegram-Init-Data": "signed-telegram-init-data",
            }
            with ThreadPoolExecutor(max_workers=1) as executor:
                first = executor.submit(client.get, "/api/balance", headers=headers)
                try:
                    self.assertTrue(started.wait(2))
                    second = client.get("/api/balance", headers=headers)
                    self.assertEqual(second.status_code, 429)
                    self.assertEqual(second.json()["detail"], "authentication_service_busy")
                finally:
                    release.set()
                self.assertEqual(first.result(timeout=3).status_code, 200)
        self.assertEqual(service.ensure_calls, [(777, "", 500)])

    def test_shot_authentication_checks_are_bounded_until_worker_finishes(self):
        started = threading.Event()
        release = threading.Event()

        def slow_verifier(_init_data):
            started.set()
            release.wait(3)
            return {"id": 777}

        service = FakeShotService(None)
        app = create_shot_command_app(
            pool=FakePool(),
            verify_init_data=slow_verifier,
            allowed_origins=("https://fish-staging.example.test",),
            service_factory=lambda connect: service,
            max_auth_checks=1,
        )
        with TestClient(app) as client:
            headers = {
                "Origin": "https://fish-staging.example.test",
                "X-Telegram-Init-Data": "signed-telegram-init-data",
            }
            body = {
                "command_id": str(uuid.uuid4()),
                "x": 0.4,
                "y": 0.6,
                "amount": 5,
            }
            with ThreadPoolExecutor(max_workers=1) as executor:
                first = executor.submit(client.post, "/api/shoot", json=body, headers=headers)
                try:
                    self.assertTrue(started.wait(2))
                    second = client.post(
                        "/api/shoot",
                        json={**body, "command_id": str(uuid.uuid4())},
                        headers=headers,
                    )
                    self.assertEqual(second.status_code, 429)
                    self.assertEqual(second.json()["detail"], "authentication_service_busy")
                finally:
                    release.set()
                self.assertEqual(first.result(timeout=3).status_code, 200)
        self.assertEqual(len(service.calls), 1)
        self.assertEqual(service.calls[0][0], 777)

    def test_authentication_check_limit_must_be_bounded(self):
        for value in (0, 129, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                create_shot_command_app(
                    pool=FakePool(),
                    verify_init_data=self.verifier,
                    allowed_origins=("https://fish-staging.example.test",),
                    max_auth_checks=value,
                )

    def test_private_balance_and_shot_responses_are_never_cached(self):
        balance = self.client.get(
            "/api/balance",
            headers={
                "Origin": "https://fish-staging.example.test",
                "X-Telegram-Init-Data": "signed-telegram-init-data",
            },
        )
        self.assertEqual(balance.status_code, 200)
        self.assertEqual(balance.headers.get("cache-control"), "no-store, private")
        self.assertEqual(balance.headers.get("pragma"), "no-cache")

        shot = self.post_shot()
        self.assertEqual(shot.status_code, 200)
        self.assertEqual(shot.headers.get("cache-control"), "no-store, private")
        self.assertEqual(shot.headers.get("pragma"), "no-cache")

    def test_private_api_errors_are_also_never_cached(self):
        response = self.client.get(
            "/api/balance",
            headers={"Origin": "https://fish-staging.example.test"},
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers.get("cache-control"), "no-store, private")
        self.assertEqual(response.headers.get("pragma"), "no-cache")

    def test_balance_uses_verified_telegram_identity(self):
        response = self.client.get(
            "/api/balance",
            headers={
                "Origin": "https://fish-staging.example.test",
                "X-Telegram-Init-Data": "signed-telegram-init-data",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"ok": True, "coins": 100, "banned": False})
        self.assertEqual(self.service.ensure_calls, [(777, "fish_player", 500)])

    def test_balance_provisions_verified_player_before_returning_banned_status(self):
        self.service.ensure_result = {
            "ok": True, "coins": 500, "banned": True, "welcome_granted": True
        }
        self.service.ensure_result = {
            "ok": True, "coins": 500, "banned": True, "welcome_granted": True
        }
        response = self.client.get(
            "/api/balance",
            headers={
                "Origin": "https://fish-staging.example.test",
                "X-Telegram-Init-Data": "signed-telegram-init-data",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"ok": True, "coins": 500, "banned": True})
        self.assertEqual(self.service.ensure_calls, [(777, "fish_player", 500)])

    def test_balance_fails_closed_when_account_provisioning_fails(self):
        self.service.ensure_error = RuntimeError("database unavailable")
        response = self.client.get(
            "/api/balance",
            headers={
                "Origin": "https://fish-staging.example.test",
                "X-Telegram-Init-Data": "signed-telegram-init-data",
            },
        )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"], "balance_service_unavailable")
        self.assertEqual(self.service.ensure_calls, [(777, "fish_player", 500)])

    def test_balance_rejects_missing_telegram_auth(self):
        response = self.client.get(
            "/api/balance",
            headers={"Origin": "https://fish-staging.example.test"},
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.service.ensure_calls, [])

    def test_balance_rejects_untrusted_origin(self):
        response = self.client.get(
            "/api/balance",
            headers={
                "Origin": "https://attacker.example.test",
                "X-Telegram-Init-Data": "signed-telegram-init-data",
            },
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.service.balance_calls, [])

    def test_uses_verified_telegram_identity_not_browser_user_id(self):
        response = self.post_shot()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.service.calls[0][0], 777)
        self.assertEqual(self.service.calls[0][2:], (0.4, 0.6, 5))
        self.assertEqual(self.service.ensure_calls, [(777, "fish_player", 500)])

    def test_shot_fails_closed_if_account_provisioning_fails(self):
        self.service.ensure_error = RuntimeError("database unavailable")
        response = self.post_shot()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"], "shot_service_unavailable")
        self.assertEqual(self.service.ensure_calls, [(777, "fish_player", 500)])
        self.assertEqual(self.service.calls, [])

    def test_missing_telegram_initdata_is_rejected(self):
        response = self.client.post(
            "/api/shoot",
            json={"command_id": str(uuid.uuid4()), "x": 0.4, "y": 0.6, "amount": 5},
            headers={"Origin": "https://fish-staging.example.test"},
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.service.calls, [])

    def test_invalid_telegram_initdata_is_rejected(self):
        self.verifier.side_effect = ValueError("bad signature")
        response = self.post_shot()
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.service.calls, [])

    def test_untrusted_origin_is_rejected(self):
        response = self.client.post(
            "/api/shoot",
            json={"command_id": str(uuid.uuid4()), "x": 0.4, "y": 0.6, "amount": 5},
            headers={
                "Origin": "https://attacker.example.test",
                "X-Telegram-Init-Data": "signed-telegram-init-data",
            },
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.service.calls, [])

    def test_browser_cannot_supply_a_player_id(self):
        response = self.post_shot(player_id=123456)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.service.calls, [])

    def test_amount_must_be_between_one_and_fifty(self):
        for amount in (0, 51, True):
            with self.subTest(amount=amount):
                response = self.post_shot(amount=amount)
                self.assertEqual(response.status_code, 422)
        self.assertEqual(self.service.calls, [])

    def test_coordinates_must_be_in_unit_square(self):
        for x, y in ((-0.1, 0.5), (0.5, 1.1), (True, 0.5), ("0.5", 0.5)):
            with self.subTest(x=x, y=y):
                response = self.post_shot(x=x, y=y)
                self.assertEqual(response.status_code, 422)
        self.assertEqual(self.service.calls, [])

    def test_command_id_must_be_a_canonical_uuid(self):
        for command_id in ("bad", "x" * 36, "00000000-0000-0000-0000-00000000000g"):
            with self.subTest(command_id=command_id):
                response = self.post_shot(command_id=command_id)
                self.assertEqual(response.status_code, 422)
        self.assertEqual(self.service.calls, [])

    def test_unexpected_fields_are_rejected(self):
        response = self.post_shot(admin=True)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.service.calls, [])


if __name__ == "__main__":
    unittest.main()
