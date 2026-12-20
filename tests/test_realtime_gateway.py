import asyncio
import json
import threading
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocket, WebSocketDisconnect

from realtime_gateway import GatewayRejected, _valid_broker_event, install_world_websocket, parse_auth_message
from realtime_protocol import encode_world_event


class _IdleBroker:
    async def listen(self, world_id, *, ready=None):
        if ready is not None:
            ready.set()
        await __import__("asyncio").Event().wait()
        if False:
            yield b""


class _ForeignWorldBroker:
    async def listen(self, world_id, *, ready=None):
        if ready is not None:
            ready.set()
        yield encode_world_event("another-world", 8, "fish_moved", {"dt": 0.1, "moved_fish": 1})
        await __import__("asyncio").Event().wait()


class _StaleThenFreshBroker:
    async def listen(self, world_id, *, ready=None):
        if ready is not None:
            ready.set()
        # The snapshot already includes sequence 7. A delayed duplicate must
        # be ignored while the next authoritative event is delivered.
        yield encode_world_event(world_id, 7, "fish_moved", {"dt": 0.1, "moved_fish": 1})
        yield encode_world_event(world_id, 8, "fish_moved", {"dt": 0.1, "moved_fish": 2})
        await __import__("asyncio").Event().wait()


class _GapBroker:
    async def listen(self, world_id, *, ready=None):
        if ready is not None:
            ready.set()
        yield encode_world_event(world_id, 9, "fish_moved", {"dt": 0.1, "moved_fish": 1})
        await __import__("asyncio").Event().wait()



class _GapThenFreshBroker:
    async def listen(self, world_id, *, ready=None):
        if ready is not None:
            ready.set()
        # Sequence 9 forces a snapshot refresh; sequence 10 must still be
        # delivered from the queue after that refresh completes.
        yield encode_world_event(world_id, 9, "fish_moved", {"dt": 0.1, "moved_fish": 1})
        yield encode_world_event(world_id, 10, "fish_moved", {"dt": 0.1, "moved_fish": 2})
        await __import__("asyncio").Event().wait()


class _OverflowBroker:
    async def listen(self, world_id, *, ready=None):
        if ready is not None:
            ready.set()
        for sequence in range(1, 130):
            yield encode_world_event(
                world_id, sequence, "fish_moved",
                {"dt": 0.1, "moved_fish": 1},
            )
        await __import__("asyncio").Event().wait()


class _ConcurrentSendBroker:
    def __init__(self):
        self.pong_started = asyncio.Event()

    async def listen(self, world_id, *, ready=None):
        if ready is not None:
            ready.set()
        # Force a world event to arrive while the gateway is sending pong.
        await self.pong_started.wait()
        yield encode_world_event(world_id, 8, "fish_moved", {"dt": 0.1, "moved_fish": 1})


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

    def test_rejects_duplicate_keys_and_non_standard_json_constants(self):
        for raw in (
            '{"type":"auth","type":"ping","init_data":"x"}',
            '{"type":"auth","init_data":"x","init_data":"y"}',
            '{"type":"auth","init_data":NaN}',
            '{"type":"auth","init_data":Infinity}',
            '{"type":"auth","init_data":-Infinity}',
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


class RealtimeBrokerEventValidationTests(unittest.TestCase):
    def event(self, event_type, payload):
        return {"type": event_type, "payload": payload}

    def test_accepts_valid_world_events_including_spawn_entity_type_shape(self):
        entity = {
            "fish_id": "spawn-1", "entity_type": "golden_fish",
            "x": 0.5, "y": 0.5, "vx": 0.02, "vy": -0.01,
            "radius": 0.045, "reward": 80,
        }
        strong_scorpion = {
            "fish_id": "spawn-2", "entity_type": "strong_scorpion",
            "x": 0.6, "y": 0.5, "vx": -0.02, "vy": 0.01,
            "radius": 0.055, "reward": 0,
        }
        cases = (
            ("fish_moved", {"dt": 0.1, "moved_fish": 24}),
            ("fish_removed", {"fish_ids": ["fish-1", "fish-2"]}),
            ("fish_spawned", {"entities": [entity]}),
            ("fish_spawned", {"entities": [strong_scorpion]}),
            ("shot_resolved", {
                "hit": True, "amount": 5, "reward": 80,
                "entity_type": "golden_fish", "fish_id": "fish-1",
            }),
            ("shot_resolved", {
                "hit": True, "amount": 50, "reward": 15000,
                "entity_type": "strong_scorpion", "fish_id": "scorpion-1",
            }),
            ("shot_resolved", {
                "hit": False, "amount": 1, "reward": 0,
                "entity_type": None, "fish_id": None,
            }),
        )
        for event_type, payload in cases:
            with self.subTest(event_type=event_type):
                self.assertTrue(_valid_broker_event(self.event(event_type, payload)))

    def test_rejects_malformed_or_impossible_broker_payloads(self):
        cases = (
            ("fish_moved", {"dt": 0, "moved_fish": 1}),
            ("fish_moved", {"dt": 0.1, "moved_fish": 25}),
            ("fish_removed", {"fish_ids": ["same", "same"]}),
            ("fish_spawned", {"entities": [{
                "fish_id": "bad", "entity_type": "unknown",
                "x": 0.5, "y": 0.5, "vx": 0, "vy": 0,
                "radius": 0.04, "reward": 0,
            }]}),
            ("shot_resolved", {
                "hit": False, "amount": 1, "reward": 1,
                "entity_type": None, "fish_id": None,
            }),
            ("shot_resolved", {
                "hit": True, "amount": 51, "reward": 5,
                "entity_type": "fish", "fish_id": "fish-1",
            }),
            ("shot_resolved", {
                "hit": True, "amount": 2, "reward": 599,
                "entity_type": "strong_scorpion", "fish_id": "scorpion-1",
            }),
        )
        for event_type, payload in cases:
            with self.subTest(event_type=event_type, payload=payload):
                self.assertFalse(_valid_broker_event(self.event(event_type, payload)))



class RealtimeGatewayRouteTests(unittest.TestCase):
    def make_client(self, *, banned=False, verifier=None, ban_lookup=None, broker=None, snapshot_loader=None, max_connections=2, max_auth_checks=64):
        app = FastAPI()
        install_world_websocket(
            app,
            broker=broker or _IdleBroker(),
            snapshot_loader=snapshot_loader or (lambda: {
                "world_id": "ethiopia-public-ocean",
                "sequence": 7,
                "fish": [{
                    "fish_id": "fish-1", "kind": "fish",
                    "x": 0.5, "y": 0.5, "vx": 0.01, "vy": 0,
                    "radius": 0.05, "reward": 5,
                }],
            }),
            verify_init_data=verifier or (lambda value: {"id": 12345}),
            player_is_banned=ban_lookup or (lambda user_id: banned),
            allowed_origins={"https://game.example"},
            max_connections=max_connections,
            max_auth_checks=max_auth_checks,
        )
        return TestClient(app)

    def test_rejects_malformed_allowed_origins(self):
        for origin in (
            "https://user:pass@game.example",
            "https://game.example/path",
            "https://game.example?debug=1",
            "https://game.example:invalid",
            "http://game.example",
        ):
            with self.subTest(origin=origin):
                app = FastAPI()
                with self.assertRaises(ValueError):
                    install_world_websocket(
                        app,
                        broker=_IdleBroker(),
                        snapshot_loader=lambda: {},
                        verify_init_data=lambda value: {"id": 1},
                        player_is_banned=lambda user_id: False,
                        allowed_origins={origin},
                    )

    def test_rejects_excessive_per_process_connection_cap(self):
        app = FastAPI()
        with self.assertRaisesRegex(ValueError, "per-process safety limit"):
            install_world_websocket(
                app,
                broker=_IdleBroker(),
                snapshot_loader=lambda: {},
                verify_init_data=lambda value: {"id": 1},
                player_is_banned=lambda user_id: False,
                allowed_origins={"https://game.example"},
                max_connections=10_001,
            )

    def test_rejects_connections_when_per_process_slots_are_full(self):
        client = self.make_client(max_connections=1)
        with client.websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as first:
            first.send_text('{"type":"auth","init_data":"valid-signed-data"}')
            self.assertEqual(first.receive_json()["type"], "snapshot")
            with self.assertRaises(WebSocketDisconnect) as caught:
                with client.websocket_connect(
                    "/ws/world", headers={"origin": "https://game.example"}
                ):
                    self.fail("connection above configured capacity must be rejected")
            self.assertEqual(caught.exception.code, 1013)

    def test_rejects_unlisted_origin_before_accept(self):
        with self.assertRaises(WebSocketDisconnect) as caught:
            with self.make_client().websocket_connect(
                "/ws/world", headers={"origin": "https://evil.example"}
            ):
                self.fail("unlisted Origin must be rejected before accept")
        self.assertEqual(caught.exception.code, 1008)

    def test_authenticates_sends_snapshot_and_answers_ping(self):
        with self.make_client().websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as websocket:
            websocket.send_text('{"type":"auth","init_data":"valid-signed-data"}')
            snapshot = websocket.receive_json()
            self.assertEqual(snapshot["type"], "snapshot")
            self.assertEqual(snapshot["world_id"], "ethiopia-public-ocean")
            self.assertEqual(snapshot["sequence"], 7)
            self.assertEqual(snapshot["payload"]["fish"], [{
                "fish_id": "fish-1", "kind": "fish",
                "x": 0.5, "y": 0.5, "vx": 0.01, "vy": 0,
                "radius": 0.05, "reward": 5,
            }])
            websocket.send_text('{"type":"ping"}')
            self.assertEqual(websocket.receive_json(), {"type": "pong"})


    def test_rejects_missing_oversized_or_malformed_snapshot_entities(self):
        valid_fish = {
            "fish_id": "fish-1", "kind": "fish",
            "x": 0.5, "y": 0.5, "vx": 0.01, "vy": 0,
            "radius": 0.05, "reward": 5,
        }
        invalid_fish = (
            {**valid_fish, "kind": "unknown"},
            {**valid_fish, "reward": 0},
            {**valid_fish, "kind": "golden_fish", "reward": 79},
            {**valid_fish, "kind": "shark", "reward": 1},
            {**valid_fish, "kind": "shark", "reward": 401},
            {**valid_fish, "x": 1.1},
            {**valid_fish, "vx": float("nan")},
            {**valid_fish, "radius": 0},
            {**valid_fish, "unexpected": "field"},
            {**valid_fish, "fish_id": ""},
        )
        invalid_snapshots = [
            {"world_id": "ethiopia-public-ocean", "sequence": 7},
            {
                "world_id": "ethiopia-public-ocean",
                "sequence": 7,
                "fish": [{} for _ in range(25)],
            },
            *(
                {
                    "world_id": "ethiopia-public-ocean",
                    "sequence": 7,
                    "fish": [entity],
                }
                for entity in invalid_fish
            ),
            {
                "world_id": "ethiopia-public-ocean",
                "sequence": 7,
                "fish": [valid_fish, dict(valid_fish)],
            },
        ]
        for snapshot in invalid_snapshots:
            with self.subTest(snapshot_keys=tuple(snapshot)):
                with self.make_client(
                    snapshot_loader=lambda snapshot=snapshot: snapshot
                ).websocket_connect(
                    "/ws/world", headers={"origin": "https://game.example"}
                ) as websocket:
                    websocket.send_text(
                        '{"type":"auth","init_data":"valid-signed-data"}'
                    )
                    with self.assertRaises(WebSocketDisconnect) as caught:
                        websocket.receive_text()
                self.assertEqual(caught.exception.code, 1013)

    def test_accepts_valid_snapshot_entities_for_every_arcade_kind(self):
        entities = [
            {
                "fish_id": "ordinary", "kind": "fish",
                "x": 0.5, "y": 0.5, "vx": 0.06, "vy": -0.04,
                "radius": 0.035, "reward": 1000,
            },
            {
                "fish_id": "golden", "kind": "golden_fish",
                "x": 0.2, "y": 0.8, "vx": -0.03, "vy": 0.02,
                "radius": 0.045, "reward": 80,
            },
            *[
                {
                    "fish_id": kind, "kind": kind,
                    "x": 0.4, "y": 0.6, "vx": 0.01, "vy": 0.01,
                    "radius": 0.04,
                    "reward": 30 if kind == "shark" else 0,
                }
                for kind in ("shark", "scorpion", "bomb")
            ],
        ]
        snapshot = {
            "world_id": "ethiopia-public-ocean",
            "sequence": 7,
            "fish": entities,
        }
        with self.make_client(snapshot_loader=lambda: snapshot).websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as websocket:
            websocket.send_text('{"type":"auth","init_data":"valid-signed-data"}')
            received = websocket.receive_json()
        self.assertEqual(received["type"], "snapshot")
        self.assertEqual(received["payload"]["fish"], entities)

    def test_rate_limits_realtime_ping_frames(self):
        with self.make_client().websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as websocket:
            websocket.send_text('{"type":"auth","init_data":"valid-signed-data"}')
            self.assertEqual(websocket.receive_json()["type"], "snapshot")
            websocket.send_text('{"type":"ping"}')
            self.assertEqual(websocket.receive_json(), {"type": "pong"})
            websocket.send_text('{"type":"ping"}')
            with self.assertRaises(WebSocketDisconnect) as caught:
                websocket.receive_text()
        self.assertEqual(caught.exception.code, 1008)

    def test_rejects_broker_events_from_another_world(self):
        with self.make_client(broker=_ForeignWorldBroker()).websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as websocket:
            websocket.send_text('{"type":"auth","init_data":"valid-signed-data"}')
            self.assertEqual(websocket.receive_json()["type"], "snapshot")
            with self.assertRaises(WebSocketDisconnect) as caught:
                websocket.receive_text()
        self.assertEqual(caught.exception.code, 1008)


    def test_ignores_stale_broker_events_and_delivers_next_sequence(self):
        with self.make_client(broker=_StaleThenFreshBroker()).websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as websocket:
            websocket.send_text('{"type":"auth","init_data":"valid-signed-data"}')
            snapshot = websocket.receive_json()
            self.assertEqual(snapshot["type"], "snapshot")
            self.assertEqual(snapshot["sequence"], 7)
            event = websocket.receive_json()
            self.assertEqual(event["type"], "fish_moved")
            self.assertEqual(event["sequence"], 8)
            self.assertEqual(event["payload"]["moved_fish"], 2)

    def test_gap_recovery_delivers_queued_events_after_authoritative_snapshot(self):
        calls = []

        def snapshot_loader():
            calls.append(len(calls))
            return {
                "world_id": "ethiopia-public-ocean",
                "sequence": 7 if len(calls) == 1 else 9,
                "fish": [],
            }

        with self.make_client(
            broker=_GapThenFreshBroker(), snapshot_loader=snapshot_loader
        ).websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as websocket:
            websocket.send_text('{"type":"auth","init_data":"valid-signed-data"}')
            initial = websocket.receive_json()
            self.assertEqual(initial["type"], "snapshot")
            self.assertEqual(initial["sequence"], 7)

            recovered = websocket.receive_json()
            self.assertEqual(recovered["type"], "snapshot")
            self.assertEqual(recovered["sequence"], 9)

            event = websocket.receive_json()
            self.assertEqual(event["type"], "fish_moved")
            self.assertEqual(event["sequence"], 10)
            self.assertEqual(event["payload"]["moved_fish"], 2)

        self.assertEqual(len(calls), 2)

    def test_disconnects_client_when_broker_queue_overflows(self):
        with self.make_client(broker=_OverflowBroker()).websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as websocket:
            websocket.send_text('{"type":"auth","init_data":"valid-signed-data"}')
            initial = websocket.receive_json()
            self.assertEqual(initial["type"], "snapshot")
            with self.assertRaises(WebSocketDisconnect) as caught:
                websocket.receive_text()

        # A bounded queue must shed a slow consumer rather than allow
        # unbounded memory growth or silently skip world events.
        self.assertEqual(caught.exception.code, 1013)

    def test_rejects_stale_snapshot_during_sequence_gap_recovery(self):
        calls = []

        def stale_snapshot():
            calls.append(len(calls))
            return {
                "world_id": "ethiopia-public-ocean",
                "sequence": 7 if len(calls) == 1 else 8,
                "fish": [],
            }

        with self.make_client(
            broker=_GapBroker(), snapshot_loader=stale_snapshot
        ).websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as websocket:
            websocket.send_text('{"type":"auth","init_data":"valid-signed-data"}')
            self.assertEqual(websocket.receive_json()["sequence"], 7)
            with self.assertRaises(WebSocketDisconnect) as caught:
                websocket.receive_text()
        self.assertEqual(caught.exception.code, 1013)
        self.assertEqual(len(calls), 2)

    def test_stalled_snapshot_loader_times_out_without_blocking_event_loop(self):
        started = threading.Event()
        release = threading.Event()
        finished = threading.Event()

        def stalled_snapshot():
            started.set()
            release.wait(2)
            finished.set()
            return {"world_id": "ethiopia-public-ocean", "sequence": 7, "fish": []}

        client = self.make_client(snapshot_loader=stalled_snapshot)
        try:
            with patch("realtime_gateway.AUTH_TIMEOUT_SECONDS", 0.05):
                with client.websocket_connect(
                    "/ws/world", headers={"origin": "https://game.example"}
                ) as websocket:
                    websocket.send_text('{"type":"auth","init_data":"valid-signed-data"}')
                    self.assertTrue(started.wait(1))
                    with self.assertRaises(WebSocketDisconnect) as caught:
                        websocket.receive_text()
                    self.assertEqual(caught.exception.code, 1013)
        finally:
            release.set()
        self.assertTrue(finished.wait(1))
    def test_temporary_snapshot_failure_uses_server_error_close_code(self):
        def unavailable_snapshot():
            raise RuntimeError("database temporarily unavailable")

        with self.make_client(snapshot_loader=unavailable_snapshot).websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as websocket:
            websocket.send_text('{"type":"auth","init_data":"valid-signed-data"}')
            with self.assertRaises(WebSocketDisconnect) as caught:
                websocket.receive_text()
        self.assertEqual(caught.exception.code, 1011)

    def test_auth_checks_are_bounded_and_release_slots_after_worker_finishes(self):
        started = threading.Event()
        release = threading.Event()

        def slow_verifier(value):
            started.set()
            release.wait(3)
            return {"id": 12345}

        client = self.make_client(verifier=slow_verifier, max_connections=2, max_auth_checks=1)

        def first_connection():
            with client.websocket_connect(
                "/ws/world", headers={"origin": "https://game.example"}
            ) as websocket:
                websocket.send_text('{"type":"auth","init_data":"valid-signed-data"}')
                return websocket.receive_json()["type"]

        with ThreadPoolExecutor(max_workers=1) as executor:
            first = executor.submit(first_connection)
            try:
                self.assertTrue(started.wait(2))
                with client.websocket_connect(
                    "/ws/world", headers={"origin": "https://game.example"}
                ) as websocket:
                    websocket.send_text('{"type":"auth","init_data":"valid-signed-data"}')
                    with self.assertRaises(WebSocketDisconnect) as caught:
                        websocket.receive_text()
                    self.assertEqual(caught.exception.code, 1013)
            finally:
                release.set()
            self.assertEqual(first.result(timeout=3), "snapshot")
    def test_auth_and_ban_lookups_run_off_event_loop(self):
        worker_threads = []

        def verifier(value):
            worker_threads.append(threading.current_thread().name)
            return {"id": 12345}

        def ban_lookup(user_id):
            worker_threads.append(threading.current_thread().name)
            return False

        with self.make_client(verifier=verifier, ban_lookup=ban_lookup).websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as websocket:
            websocket.send_text('{"type":"auth","init_data":"valid-signed-data"}')
            self.assertEqual(websocket.receive_json()["type"], "snapshot")

        self.assertEqual(len(worker_threads), 2)
        self.assertTrue(all(name.startswith("asyncio_") for name in worker_threads))

    def test_rejects_invalid_telegram_signature(self):
        def invalid_verifier(value):
            raise ValueError("invalid signature")

        with self.make_client(verifier=invalid_verifier).websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as websocket:
            websocket.send_text('{"type":"auth","init_data":"invalid-signed-data"}')
            with self.assertRaises(WebSocketDisconnect) as caught:
                websocket.receive_text()
        self.assertEqual(caught.exception.code, 1008)

    def test_rejects_banned_user(self):
        with self.make_client(banned=True).websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as websocket:
            websocket.send_text('{"type":"auth","init_data":"valid-signed-data"}')
            with self.assertRaises(WebSocketDisconnect) as caught:
                websocket.receive_text()
        self.assertEqual(caught.exception.code, 1008)


    def test_serializes_concurrent_pong_and_world_event_writes(self):
        broker = _ConcurrentSendBroker()
        client = self.make_client(broker=broker)
        original_send_text = WebSocket.send_text
        active_sends = 0
        maximum_concurrent_sends = 0

        async def observed_send_text(websocket, data):
            nonlocal active_sends, maximum_concurrent_sends
            active_sends += 1
            maximum_concurrent_sends = max(maximum_concurrent_sends, active_sends)
            try:
                if json.loads(data).get("type") == "pong":
                    broker.pong_started.set()
                # Widen the overlap window so a missing gateway send lock
                # would permit concurrent ASGI sends.
                await asyncio.sleep(0.03)
                return await original_send_text(websocket, data)
            finally:
                active_sends -= 1

        with patch.object(WebSocket, "send_text", observed_send_text):
            with client.websocket_connect(
                "/ws/world", headers={"origin": "https://game.example"}
            ) as websocket:
                websocket.send_text('{"type":"auth","init_data":"valid-signed-data"}')
                self.assertEqual(websocket.receive_json()["type"], "snapshot")
                websocket.send_text('{"type":"ping"}')
                self.assertEqual(websocket.receive_json(), {"type": "pong"})
                event = websocket.receive_json()
                self.assertEqual(event["type"], "fish_moved")
                self.assertEqual(event["sequence"], 8)

        self.assertEqual(maximum_concurrent_sends, 1)


if __name__ == "__main__":
    unittest.main()
