"""Full PostgreSQL shot -> transactional outbox -> Redis -> WebSocket test."""
import asyncio
import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg
from fastapi import FastAPI
from fastapi.testclient import TestClient
from redis.asyncio import Redis as AsyncRedis

from postgres_outbox_dispatcher import PostgresOutboxDispatcher
from postgres_shot_service import PostgresShotService
from postgres_world_service import PostgresWorldService
from realtime_gateway import install_world_websocket
from redis_world_broker import RedisWorldBroker

DATABASE_URL = os.getenv("TEST_DATABASE_URL")
REDIS_URL = os.getenv("TEST_REDIS_URL")


@unittest.skipUnless(DATABASE_URL and REDIS_URL, "PostgreSQL and Redis URLs are required")
class PostgresToWebSocketEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.world = "full-e2e-" + uuid.uuid4().hex
        self.player_id = 700000000 + int(uuid.uuid4().hex[:7], 16)
        self.observer_id = self.player_id + 1
        self.command_id = str(uuid.uuid4())
        self.fish_id = str(uuid.uuid4())
        self.connect = lambda: psycopg.connect(DATABASE_URL)

        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("INSERT INTO game_worlds(world_id) VALUES (%s)", (self.world,))
            for user_id, username in (
                (self.player_id, "e2e-shooter"),
                (self.observer_id, "e2e-observer"),
            ):
                cur.execute(
                    "INSERT INTO players(user_id, username) VALUES (%s, %s)",
                    (user_id, username),
                )
                cur.execute(
                    "INSERT INTO coin_accounts(user_id, balance) VALUES (%s, 100)",
                    (user_id,),
                )
            cur.execute(
                """INSERT INTO world_fish
                   (world_id, fish_id, x, y, vx, vy, radius, reward)
                   VALUES (%s, %s, 0.5, 0.5, 0.1, 0, 0.1, 5)""",
                (self.world, self.fish_id),
            )

        self.gateway_redis = AsyncRedis.from_url(REDIS_URL, decode_responses=False)

        class GatewayRedisBroker:
            async def listen(inner_self, world_id, *, ready=None):
                broker = RedisWorldBroker(self.gateway_redis)
                async for raw in broker.listen(world_id, ready=ready):
                    yield raw

        self.app = FastAPI()

        def load_snapshot():
            with self.connect() as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT sequence FROM game_worlds WHERE world_id=%s",
                    (self.world,),
                )
                sequence = int(cur.fetchone()[0])
                cur.execute(
                    """SELECT fish_id, entity_type, x, y, vx, vy, radius, reward FROM world_fish
                       WHERE world_id=%s ORDER BY spawned_at, fish_id""",
                    (self.world,),
                )
                fish = [
                    {
                        "fish_id": str(row[0]), "kind": str(row[1]),
                        "x": float(row[2]), "y": float(row[3]),
                        "vx": float(row[4]), "vy": float(row[5]),
                        "radius": float(row[6]), "reward": int(row[7]),
                    }
                    for row in cur.fetchall()
                ]
            return {"world_id": self.world, "sequence": sequence, "fish": fish}

        install_world_websocket(
            self.app,
            broker=GatewayRedisBroker(),
            snapshot_loader=load_snapshot,
            verify_init_data=lambda value: {
                "id": {
                    "valid-test-init-data-player-1": self.player_id,
                    "valid-test-init-data-player-1-reconnect": self.player_id,
                    "valid-test-init-data-player-2": self.observer_id,
                }[value]
            },
            player_is_banned=lambda user_id: False,
            world_id=self.world,
            allowed_origins={"https://game.example"},
        )
        self.client = TestClient(self.app)

    def tearDown(self):
        self.client.close()
        asyncio.run(self.gateway_redis.aclose())
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM world_event_outbox WHERE world_id=%s", (self.world,))
            cur.execute(
                "DELETE FROM shot_commands WHERE player_id = ANY(%s)",
                ([self.player_id, self.observer_id],),
            )
            cur.execute(
                "DELETE FROM coin_ledger WHERE user_id = ANY(%s)",
                ([self.player_id, self.observer_id],),
            )
            cur.execute(
                "DELETE FROM coin_accounts WHERE user_id = ANY(%s)",
                ([self.player_id, self.observer_id],),
            )
            cur.execute("DELETE FROM world_fish WHERE world_id=%s", (self.world,))
            cur.execute(
                "DELETE FROM players WHERE user_id = ANY(%s)",
                ([self.player_id, self.observer_id],),
            )
            cur.execute("DELETE FROM game_worlds WHERE world_id=%s", (self.world,))

    def test_shot_event_flows_from_postgres_outbox_to_websocket_client(self):
        with self.client.websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as first, self.client.websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as second:
            first.send_text(
                '{"type":"auth","init_data":"valid-test-init-data-player-1"}'
            )
            second.send_text(
                '{"type":"auth","init_data":"valid-test-init-data-player-2"}'
            )
            snapshots = [first.receive_json(), second.receive_json()]
            for snapshot in snapshots:
                self.assertEqual(snapshot["type"], "snapshot")
                self.assertEqual(snapshot["sequence"], 0)
                self.assertEqual(snapshot["payload"]["fish"][0]["fish_id"], self.fish_id)
                self.assertEqual(snapshot["payload"]["fish"][0]["kind"], "fish")

            # A server-authoritative tick moves the shared fish and creates
            # sequence 1 before either player fires.
            tick = PostgresWorldService(self.connect, world_id=self.world).tick(0.5)
            self.assertEqual(tick["sequence"], 1)
            self.assertEqual(tick["moved_fish"], 1)
            moved_snapshot = PostgresWorldService(
                self.connect, world_id=self.world
            ).snapshot()
            self.assertAlmostEqual(moved_snapshot["fish"][0]["x"], 0.55)
            self.assertAlmostEqual(moved_snapshot["fish"][0]["y"], 0.5)

            shot = PostgresShotService(self.connect, world_id=self.world).fire(
                self.player_id, self.command_id, 0.55, 0.5, 2
            )
            self.assertTrue(shot["ok"])
            self.assertTrue(shot["hit"])
            self.assertEqual(shot["reward"], 5)
            self.assertEqual(shot["sequence"], 2)

            publisher_redis = AsyncRedis.from_url(REDIS_URL, decode_responses=False)
            async def dispatch():
                try:
                    dispatcher = PostgresOutboxDispatcher(
                        self.connect, RedisWorldBroker(publisher_redis).publish
                    )
                    first_batch = await dispatcher.dispatch_once()
                    second_batch = await dispatcher.dispatch_once()
                    return first_batch, second_batch
                finally:
                    await publisher_redis.aclose()

            batches = asyncio.run(dispatch())
            self.assertEqual(
                batches,
                (
                    {"claimed": 1, "published": 1, "failed": 0},
                    {"claimed": 1, "published": 1, "failed": 0},
                ),
            )

            # Both independently authenticated players must observe the same
            # ordered movement and shot events from the Redis fan-out.
            for websocket in (first, second):
                movement = websocket.receive_json()
                self.assertEqual(movement["world_id"], self.world)
                self.assertEqual(movement["sequence"], 1)
                self.assertEqual(movement["type"], "fish_moved")
                self.assertEqual(movement["payload"]["moved_fish"], 1)

                event = websocket.receive_json()
                self.assertEqual(event["world_id"], self.world)
                self.assertEqual(event["sequence"], 2)
                self.assertEqual(event["type"], "shot_resolved")
                self.assertEqual(event["payload"]["hit"], True)
                self.assertEqual(event["payload"]["reward"], 5)
                self.assertEqual(event["payload"]["fish_id"], self.fish_id)
                # Public world events must never disclose a player's private balance.
                self.assertNotIn("coins", event["payload"])

            with self.connect() as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT user_id, balance FROM coin_accounts WHERE user_id = ANY(%s)",
                    ([self.player_id, self.observer_id],),
                )
                balances = dict(cur.fetchall())
                self.assertEqual(balances[self.player_id], 103)
                self.assertEqual(balances[self.observer_id], 100)
                cur.execute(
                    """SELECT published_at FROM world_event_outbox
                       WHERE world_id=%s AND sequence IN (1, 2)
                       ORDER BY sequence""",
                    (self.world,),
                )
                self.assertEqual([row[0] is not None for row in cur.fetchall()], [True, True])

        # A disconnected player must recover from the authoritative snapshot,
        # resume at the latest world sequence, and retain the same private
        # account balance without replaying the previous shot transaction.
        with self.client.websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as reconnected:
            reconnected.send_text(
                '{"type":"auth","init_data":"valid-test-init-data-player-1-reconnect"}'
            )
            resumed = reconnected.receive_json()
            self.assertEqual(resumed["type"], "snapshot")
            self.assertEqual(resumed["world_id"], self.world)
            self.assertEqual(resumed["sequence"], 2)
            # The successful shot consumed this fish; reconnect must not resurrect it.
            self.assertEqual(resumed["payload"]["fish"], [])
            with self.connect() as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT balance FROM coin_accounts WHERE user_id=%s",
                    (self.player_id,),
                )
                self.assertEqual(cur.fetchone()[0], 103)
                cur.execute(
                    "SELECT COUNT(*) FROM shot_commands WHERE player_id=%s",
                    (self.player_id,),
                )
                self.assertEqual(cur.fetchone()[0], 1)


    def test_twenty_concurrent_shots_fan_out_in_order_to_both_players(self):
        command_ids = [str(uuid.uuid4()) for _ in range(20)]
        players = [self.player_id, self.observer_id]

        with self.client.websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as first, self.client.websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as second:
            first.send_text(
                '{"type":"auth","init_data":"valid-test-init-data-player-1"}'
            )
            second.send_text(
                '{"type":"auth","init_data":"valid-test-init-data-player-2"}'
            )
            for websocket in (first, second):
                snapshot = websocket.receive_json()
                self.assertEqual(snapshot["type"], "snapshot")
                self.assertEqual(snapshot["sequence"], 0)
                self.assertEqual(snapshot["payload"]["fish"][0]["fish_id"], self.fish_id)

            def fire(index):
                return PostgresShotService(
                    self.connect, world_id=self.world
                ).fire(
                    players[index % 2], command_ids[index], 0.5, 0.5, 1
                )

            with ThreadPoolExecutor(max_workers=20) as pool:
                futures = [pool.submit(fire, index) for index in range(20)]
                results = [future.result(timeout=20) for future in futures]

            self.assertTrue(all(result["ok"] for result in results))
            self.assertEqual(sum(bool(result["hit"]) for result in results), 1)
            self.assertEqual(sorted(result["reward"] for result in results)[0:19], [0] * 19)
            self.assertEqual(sum(result["reward"] for result in results), 5)
            self.assertEqual(sorted(result["sequence"] for result in results), list(range(1, 21)))

            publisher_redis = AsyncRedis.from_url(REDIS_URL, decode_responses=False)

            async def dispatch_all():
                try:
                    dispatcher = PostgresOutboxDispatcher(
                        self.connect, RedisWorldBroker(publisher_redis).publish
                    )
                    batches = []
                    for _ in range(20):
                        batches.append(await dispatcher.dispatch_once())
                    return batches
                finally:
                    await publisher_redis.aclose()

            batches = asyncio.run(dispatch_all())
            self.assertTrue(all(batch["published"] == 1 for batch in batches))
            self.assertTrue(all(batch["failed"] == 0 for batch in batches))

            for websocket in (first, second):
                events = [websocket.receive_json() for _ in range(20)]
                self.assertEqual([event["sequence"] for event in events], list(range(1, 21)))
                self.assertTrue(all(event["type"] == "shot_resolved" for event in events))
                self.assertEqual(sum(bool(event["payload"]["hit"]) for event in events), 1)
                self.assertEqual(sum(event["payload"]["reward"] for event in events), 5)
                for event in events:
                    self.assertEqual(event["world_id"], self.world)
                    self.assertNotIn("coins", event["payload"])
                    self.assertNotIn("player_id", event["payload"])

            with self.connect() as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM coin_ledger WHERE user_id = ANY(%s) AND reason='fish_reward'",
                    ([self.player_id, self.observer_id],),
                )
                self.assertEqual(cur.fetchone()[0], 1)
                cur.execute(
                    "SELECT COUNT(*) FROM shot_commands WHERE player_id = ANY(%s)",
                    ([self.player_id, self.observer_id],),
                )
                self.assertEqual(cur.fetchone()[0], 20)
                cur.execute(
                    "SELECT COUNT(*) FROM world_fish WHERE world_id=%s AND fish_id=%s",
                    (self.world, self.fish_id),
                )
                self.assertEqual(cur.fetchone()[0], 0)

    def test_competing_players_resolve_one_shared_fish_once_for_both_clients(self):
        command_ids = [str(uuid.uuid4()), str(uuid.uuid4())]
        with self.client.websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as first, self.client.websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as second:
            first.send_text(
                '{"type":"auth","init_data":"valid-test-init-data-player-1"}'
            )
            second.send_text(
                '{"type":"auth","init_data":"valid-test-init-data-player-2"}'
            )
            for websocket in (first, second):
                snapshot = websocket.receive_json()
                self.assertEqual(snapshot["type"], "snapshot")
                self.assertEqual(snapshot["sequence"], 0)
                self.assertEqual(snapshot["payload"]["fish"][0]["fish_id"], self.fish_id)

            def fire(player_id, command_id):
                return PostgresShotService(
                    self.connect, world_id=self.world
                ).fire(player_id, command_id, 0.5, 0.5, 2)

            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [
                    pool.submit(fire, self.player_id, command_ids[0]),
                    pool.submit(fire, self.observer_id, command_ids[1]),
                ]
                results = [future.result(timeout=15) for future in futures]

            self.assertTrue(all(result["ok"] for result in results))
            self.assertEqual(sum(bool(result["hit"]) for result in results), 1)
            self.assertEqual(sorted(result["reward"] for result in results), [0, 5])
            self.assertEqual(sorted(result["sequence"] for result in results), [1, 2])

            publisher_redis = AsyncRedis.from_url(REDIS_URL, decode_responses=False)

            async def dispatch():
                try:
                    dispatcher = PostgresOutboxDispatcher(
                        self.connect, RedisWorldBroker(publisher_redis).publish
                    )
                    return (
                        await dispatcher.dispatch_once(),
                        await dispatcher.dispatch_once(),
                    )
                finally:
                    await publisher_redis.aclose()

            batches = asyncio.run(dispatch())
            self.assertEqual(
                batches,
                (
                    {"claimed": 1, "published": 1, "failed": 0},
                    {"claimed": 1, "published": 1, "failed": 0},
                ),
            )

            for websocket in (first, second):
                events = [websocket.receive_json(), websocket.receive_json()]
                self.assertEqual([event["sequence"] for event in events], [1, 2])
                self.assertTrue(all(event["type"] == "shot_resolved" for event in events))
                self.assertEqual(
                    sorted(event["payload"]["reward"] for event in events), [0, 5]
                )
                self.assertEqual(
                    sum(bool(event["payload"]["hit"]) for event in events), 1
                )
                for event in events:
                    self.assertEqual(event["world_id"], self.world)
                    self.assertNotIn("coins", event["payload"])
                    self.assertNotIn("player_id", event["payload"])

            with self.connect() as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT user_id, balance FROM coin_accounts WHERE user_id = ANY(%s)",
                    ([self.player_id, self.observer_id],),
                )
                balances = dict(cur.fetchall())
                self.assertEqual(sorted(balances.values()), [98, 103])
                cur.execute(
                    "SELECT COUNT(*) FROM world_fish WHERE world_id=%s AND fish_id=%s",
                    (self.world, self.fish_id),
                )
                self.assertEqual(cur.fetchone()[0], 0)
                cur.execute(
                    "SELECT COUNT(*) FROM shot_commands WHERE player_id = ANY(%s)",
                    ([self.player_id, self.observer_id],),
                )
                self.assertEqual(cur.fetchone()[0], 2)


    def test_shared_shark_hit_broadcasts_reward_without_exposing_private_balances(self):
        # Turn the fixture entity into a 30-coin shark before either client
        # connects, so both snapshots and the authoritative shot see the hazard.
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE world_fish SET entity_type='shark', reward=30 WHERE world_id=%s AND fish_id=%s",
                (self.world, self.fish_id),
            )

        with self.client.websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as first, self.client.websocket_connect(
            "/ws/world", headers={"origin": "https://game.example"}
        ) as second:
            first.send_text(
                '{"type":"auth","init_data":"valid-test-init-data-player-1"}'
            )
            second.send_text(
                '{"type":"auth","init_data":"valid-test-init-data-player-2"}'
            )
            for websocket in (first, second):
                snapshot = websocket.receive_json()
                self.assertEqual(snapshot["type"], "snapshot")
                self.assertEqual(snapshot["payload"]["fish"][0]["kind"], "shark")

            result = PostgresShotService(
                self.connect, world_id=self.world
            ).fire(self.player_id, self.command_id, 0.5, 0.5, 2)
            self.assertTrue(result["ok"])
            self.assertTrue(result["hit"])
            self.assertEqual(result["entity_type"], "shark")
            self.assertEqual(result["reward"], 30)
            self.assertEqual(result["coins"], 128)

            publisher_redis = AsyncRedis.from_url(REDIS_URL, decode_responses=False)

            async def dispatch():
                try:
                    dispatcher = PostgresOutboxDispatcher(
                        self.connect, RedisWorldBroker(publisher_redis).publish
                    )
                    return await dispatcher.dispatch_once()
                finally:
                    await publisher_redis.aclose()

            self.assertEqual(
                asyncio.run(dispatch()),
                {"claimed": 1, "published": 1, "failed": 0},
            )

            for websocket in (first, second):
                event = websocket.receive_json()
                self.assertEqual(event["world_id"], self.world)
                self.assertEqual(event["sequence"], 1)
                self.assertEqual(event["type"], "shot_resolved")
                self.assertTrue(event["payload"]["hit"])
                self.assertEqual(event["payload"]["entity_type"], "shark")
                self.assertEqual(event["payload"]["reward"], 30)
                self.assertEqual(event["payload"]["fish_id"], self.fish_id)
                self.assertNotIn("coins", event["payload"])
                self.assertNotIn("player_id", event["payload"])

            with self.connect() as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT user_id, balance FROM coin_accounts WHERE user_id = ANY(%s)",
                    ([self.player_id, self.observer_id],),
                )
                balances = dict(cur.fetchall())
                self.assertEqual(balances[self.player_id], 128)
                self.assertEqual(balances[self.observer_id], 100)
                cur.execute(
                    "SELECT COUNT(*) FROM coin_ledger WHERE user_id=%s AND reason='fish_reward'",
                    (self.player_id,),
                )
                self.assertEqual(cur.fetchone()[0], 1)
                cur.execute(
                    "SELECT COUNT(*) FROM world_fish WHERE world_id=%s AND fish_id=%s",
                    (self.world, self.fish_id),
                )
                self.assertEqual(cur.fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
