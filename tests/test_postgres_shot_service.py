"""Integration tests for PostgresShotService; run against an isolated PostgreSQL DB."""
import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg

from postgres_shot_service import PostgresShotService, ShotRejected


DATABASE_URL = os.getenv("TEST_DATABASE_URL")


@unittest.skipUnless(DATABASE_URL, "TEST_DATABASE_URL is not configured")
class PostgresShotServiceTests(unittest.TestCase):
    def setUp(self):
        self.world = "test-" + str(uuid.uuid4())
        self.players = [int(uuid.uuid4().int % 8_000_000_000_000_000_000) + 1 for _ in range(2)]
        self.players = list(dict.fromkeys(self.players))
        self.connect = lambda: psycopg.connect(DATABASE_URL)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("INSERT INTO game_worlds(world_id) VALUES (%s)", (self.world,))
            for player in self.players:
                cur.execute("INSERT INTO players(user_id) VALUES (%s)", (player,))
                cur.execute(
                    "INSERT INTO coin_accounts(user_id,balance) VALUES (%s,100)",
                    (player,),
                )
        self.service = PostgresShotService(self.connect, self.world)

    def tearDown(self):
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM world_event_outbox WHERE world_id=%s", (self.world,))
            cur.execute("DELETE FROM shot_commands WHERE player_id = ANY(%s)", (self.players,))
            cur.execute("DELETE FROM coin_ledger WHERE user_id = ANY(%s)", (self.players,))
            cur.execute("DELETE FROM coin_accounts WHERE user_id = ANY(%s)", (self.players,))
            cur.execute("DELETE FROM players WHERE user_id = ANY(%s)", (self.players,))
            cur.execute("DELETE FROM world_fish WHERE world_id=%s", (self.world,))
            cur.execute("DELETE FROM game_worlds WHERE world_id=%s", (self.world,))

    def add_fish(self, reward=12, entity_type="fish", x=0.5, y=0.5, radius=0.08):
        fish_id = uuid.uuid4()
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """INSERT INTO world_fish(world_id,fish_id,x,y,vx,vy,radius,reward,entity_type)
                   VALUES (%s,%s,%s,%s,0,0,%s,%s,%s)""",
                (self.world, fish_id, x, y, radius, reward, entity_type),
            )
        return fish_id

    def test_get_balance_is_read_only_and_reports_banned_status(self):
        self.assertEqual(
            self.service.get_balance(self.players[0]),
            {"ok": True, "coins": 100, "banned": False},
        )
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE players SET banned=TRUE WHERE user_id=%s", (self.players[0],))
        self.assertEqual(
            self.service.get_balance(self.players[0]),
            {"ok": True, "coins": 100, "banned": True},
        )
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM coin_ledger WHERE user_id=%s", (self.players[0],))
            self.assertEqual(cur.fetchone()[0], 0)

    def test_get_balance_returns_not_found_without_creating_account(self):
        missing_player = max(self.players) + 1
        self.assertEqual(
            self.service.get_balance(missing_player),
            {"ok": False, "error": "account_not_found"},
        )

    def test_first_login_creates_player_account_and_one_500_coin_welcome_grant(self):
        new_player = max(self.players) + 101
        self.players.append(new_player)
        first = self.service.ensure_player_account(new_player, "new_player")
        second = self.service.ensure_player_account(new_player, "new_player")
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE coin_accounts SET balance=321 WHERE user_id=%s",
                (new_player,),
            )
        third = self.service.ensure_player_account(new_player, "changed_username")

        self.assertEqual(first["coins"], 500)
        self.assertTrue(first["welcome_granted"])
        self.assertEqual(second["coins"], 500)
        self.assertFalse(second["welcome_granted"])
        self.assertEqual(third["coins"], 321)
        self.assertFalse(third["welcome_granted"])
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT username FROM players WHERE user_id=%s", (new_player,))
            self.assertEqual(cur.fetchone()[0], "new_player")
            cur.execute(
                "SELECT delta, balance_after, reason FROM coin_ledger WHERE user_id=%s",
                (new_player,),
            )
            self.assertEqual(cur.fetchall(), [(500, 500, "welcome_grant")])

    def test_concurrent_first_logins_grant_welcome_coins_exactly_once(self):
        new_player = max(self.players) + 202
        self.players.append(new_player)

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(
                lambda _: self.service.ensure_player_account(new_player, "racer"),
                range(8),
            ))

        self.assertEqual(sum(1 for result in results if result["welcome_granted"]), 1)
        self.assertTrue(all(result["coins"] == 500 for result in results))
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT balance FROM coin_accounts WHERE user_id=%s", (new_player,))
            self.assertEqual(cur.fetchone()[0], 500)
            cur.execute(
                """SELECT COUNT(*), COALESCE(SUM(delta), 0)
                   FROM coin_ledger WHERE user_id=%s AND reason='welcome_grant'""",
                (new_player,),
            )
            self.assertEqual(cur.fetchone(), (1, 500))

    def test_hit_charges_rewards_and_retry_is_exactly_idempotent(self):
        self.add_fish(12)
        command = str(uuid.uuid4())
        first = self.service.fire(self.players[0], command, 0.5, 0.5, 5)
        second = self.service.fire(self.players[0], command, 0.5, 0.5, 5)
        self.assertEqual(first, second)
        self.assertTrue(first["hit"])
        self.assertEqual(first["coins"], 107)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT balance FROM coin_accounts WHERE user_id=%s", (self.players[0],))
            self.assertEqual(cur.fetchone()[0], 107)
            cur.execute("SELECT COUNT(*) FROM coin_ledger WHERE user_id=%s AND command_id=%s", (self.players[0], command))
            self.assertEqual(cur.fetchone()[0], 2)
            cur.execute(
                "SELECT event_type, payload FROM world_event_outbox WHERE world_id=%s",
                (self.world,),
            )
            event_type, payload = cur.fetchone()
            self.assertEqual(event_type, "shot_resolved")
            self.assertTrue(payload["hit"])
            self.assertNotIn("coins", payload)


    def test_killed_fish_is_removed_and_cannot_pay_a_second_reward(self):
        fish_id = self.add_fish(reward=12)
        first = self.service.fire(self.players[0], str(uuid.uuid4()), 0.5, 0.5, 5)
        self.assertTrue(first["hit"])
        self.assertEqual(first["reward"], 12)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM world_fish WHERE world_id=%s AND fish_id=%s",
                (self.world, fish_id),
            )
            self.assertEqual(cur.fetchone()[0], 0)

        second = self.service.fire(self.players[0], str(uuid.uuid4()), 0.5, 0.5, 1)
        self.assertFalse(second["hit"])
        self.assertEqual(second["reward"], 0)
        self.assertEqual(second["coins"], first["coins"] - 1)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM coin_ledger WHERE user_id=%s AND reason='fish_reward'",
                (self.players[0],),
            )
            self.assertEqual(cur.fetchone()[0], 1)

    def test_hit_detection_wraps_across_horizontal_world_edge(self):
        self.add_fish(x=0.98, y=0.5, radius=0.05)
        result = self.service.fire(self.players[0], str(uuid.uuid4()), 0.02, 0.5, 2)
        self.assertTrue(result["hit"])
        self.assertEqual(result["reward"], 12)

    def test_hit_detection_wraps_across_vertical_world_edge(self):
        self.add_fish(x=0.5, y=0.98, radius=0.05)
        result = self.service.fire(self.players[0], str(uuid.uuid4()), 0.5, 0.02, 2)
        self.assertTrue(result["hit"])
        self.assertEqual(result["reward"], 12)

    def test_hit_detection_wraps_across_both_world_edges_at_corner(self):
        # The client draws wrapped copies on both axes; the authoritative
        # server must therefore use toroidal distance at a diagonal corner.
        self.add_fish(x=0.98, y=0.98, radius=0.06)
        result = self.service.fire(self.players[0], str(uuid.uuid4()), 0.02, 0.02, 2)
        self.assertTrue(result["hit"])
        self.assertEqual(result["reward"], 12)

    def test_command_id_reuse_with_changed_payload_is_rejected(self):
        command = str(uuid.uuid4())
        original = self.service.fire(self.players[0], command, 0.25, 0.5, 3)
        replay = self.service.fire(self.players[0], command, 0.25, 0.5, 3)
        self.assertEqual(original, replay)
        with self.assertRaisesRegex(ShotRejected, "different request"):
            self.service.fire(self.players[0], command, 0.25, 0.5, 4)
        with self.assertRaisesRegex(ShotRejected, "different request"):
            self.service.fire(self.players[0], command, 0.26, 0.5, 3)

    def test_shark_hit_awards_server_defined_virtual_coins_once(self):
        for player_index, reward in enumerate((30, 400)):
            with self.subTest(reward=reward):
                player_id = self.players[player_index]
                self.add_fish(reward=reward, entity_type="shark")
                result = self.service.fire(
                    player_id, str(uuid.uuid4()), 0.5, 0.5, 3
                )
                self.assertTrue(result["hit"])
                self.assertEqual(result["entity_type"], "shark")
                self.assertEqual(result["reward"], reward)
                self.assertEqual(result["coins"], 97 + reward)
                with self.connect() as conn, conn.cursor() as cur:
                    cur.execute(
                        "SELECT delta, reason FROM coin_ledger WHERE user_id=%s AND reason='fish_reward' ORDER BY ledger_id DESC LIMIT 1",
                        (player_id,),
                    )
                    self.assertEqual(cur.fetchone(), (reward, "fish_reward"))

    def test_strong_scorpion_awards_300_times_server_validated_shot_amount(self):
        for player_index, amount in enumerate((1, 2, 3, 4, 50)):
            with self.subTest(amount=amount):
                player_id = self.players[player_index % len(self.players)]
                balance_before = self.service.get_balance(player_id)["coins"]
                self.add_fish(reward=0, entity_type="strong_scorpion")
                result = self.service.fire(
                    player_id, str(uuid.uuid4()), 0.5, 0.5, amount
                )
                expected_reward = amount * 300
                self.assertTrue(result["hit"])
                self.assertEqual(result["entity_type"], "strong_scorpion")
                self.assertEqual(result["reward"], expected_reward)
                self.assertEqual(result["coins"], balance_before - amount + expected_reward)
                with self.connect() as conn, conn.cursor() as cur:
                    cur.execute(
                        "SELECT delta FROM coin_ledger WHERE user_id=%s AND reason='fish_reward' ORDER BY ledger_id DESC LIMIT 1",
                        (player_id,),
                    )
                    self.assertEqual(cur.fetchone()[0], expected_reward)

    def test_scorpion_awards_no_coins_but_bomb_awards_fixed_780(self):
        self.add_fish(reward=0, entity_type="scorpion")
        scorpion = self.service.fire(
            self.players[0], str(uuid.uuid4()), 0.5, 0.5, 3
        )
        self.assertTrue(scorpion["hit"])
        self.assertEqual(scorpion["reward"], 0)
        self.assertEqual(scorpion["coins"], 97)

        self.add_fish(reward=780, entity_type="bomb")
        bomb = self.service.fire(
            self.players[1], str(uuid.uuid4()), 0.5, 0.5, 3
        )
        self.assertTrue(bomb["hit"])
        self.assertEqual(bomb["entity_type"], "bomb")
        self.assertEqual(bomb["reward"], 780)
        self.assertEqual(bomb["coins"], 877)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT delta FROM coin_ledger WHERE user_id=%s AND reason='fish_reward' ORDER BY ledger_id DESC LIMIT 1",
                (self.players[1],),
            )
            self.assertEqual(cur.fetchone()[0], 780)

    def test_database_rejects_wrong_bomb_reward(self):
        with self.assertRaises(psycopg.errors.CheckViolation):
            with self.connect() as conn, conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO world_fish(world_id,fish_id,x,y,vx,vy,radius,reward,entity_type)
                       VALUES (%s,%s,0.5,0.5,0,0,0.08,779,'bomb')""",
                    (self.world, uuid.uuid4()),
                )

    def test_miss_still_charges_once_and_retry_does_not_charge_again(self):
        command = str(uuid.uuid4())
        first = self.service.fire(self.players[0], command, 0.1, 0.1, 4)
        second = self.service.fire(self.players[0], command, 0.1, 0.1, 4)
        self.assertEqual(first, second)
        self.assertTrue(first["ok"])
        self.assertFalse(first["hit"])
        self.assertEqual(first["coins"], 96)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT balance FROM coin_accounts WHERE user_id=%s", (self.players[0],))
            self.assertEqual(cur.fetchone()[0], 96)
            cur.execute(
                "SELECT COUNT(*) FROM coin_ledger WHERE user_id=%s AND command_id=%s",
                (self.players[0], command),
            )
            self.assertEqual(cur.fetchone()[0], 1)

    def test_miss_outbox_event_is_public_safe_and_has_no_reward(self):
        command = str(uuid.uuid4())
        result = self.service.fire(self.players[0], command, 0.1, 0.1, 4)
        self.assertFalse(result["hit"])
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT event_type, sequence, payload
                   FROM world_event_outbox WHERE world_id=%s""",
                (self.world,),
            )
            event_type, sequence, payload = cur.fetchone()
        self.assertEqual(event_type, "shot_resolved")
        self.assertEqual(sequence, result["sequence"])
        self.assertEqual(
            payload,
            {
                "hit": False,
                "amount": 4,
                "reward": 0,
                "entity_type": None,
                "fish_id": None,
            },
        )
        self.assertNotIn("coins", payload)
        self.assertNotIn("player_id", payload)
        self.assertEqual(result["coins"], 96)

    def test_banned_player_cannot_fire_or_spend_coins(self):
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE players SET banned=TRUE WHERE user_id=%s", (self.players[0],))
        result = self.service.fire(self.players[0], str(uuid.uuid4()), 0.5, 0.5, 3)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "player_banned")
        self.assertEqual(result["coins"], 100)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT balance FROM coin_accounts WHERE user_id=%s", (self.players[0],))
            self.assertEqual(cur.fetchone()[0], 100)
            cur.execute("SELECT COUNT(*) FROM coin_ledger WHERE user_id=%s", (self.players[0],))
            self.assertEqual(cur.fetchone()[0], 0)

    def test_insufficient_balance_is_recorded_without_mutation(self):
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("UPDATE coin_accounts SET balance=2 WHERE user_id=%s", (self.players[0],))
        command = str(uuid.uuid4())
        result = self.service.fire(self.players[0], command, 0.5, 0.5, 5)
        self.assertFalse(result["ok"])
        self.assertEqual(result["coins"], 2)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM coin_ledger WHERE user_id=%s", (self.players[0],))
            self.assertEqual(cur.fetchone()[0], 0)

    def test_concurrent_retry_of_same_command_is_charged_once(self):
        self.add_fish(9)
        command = str(uuid.uuid4())

        def fire(_):
            return self.service.fire(self.players[0], command, 0.5, 0.5, 4)

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = list(pool.map(fire, range(2)))
        self.assertEqual(first, second)
        self.assertEqual(first["coins"], 105)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT balance FROM coin_accounts WHERE user_id=%s", (self.players[0],))
            self.assertEqual(cur.fetchone()[0], 105)
            cur.execute(
                "SELECT COUNT(*) FROM coin_ledger WHERE user_id=%s AND command_id=%s",
                (self.players[0], command),
            )
            self.assertEqual(cur.fetchone()[0], 2)

    def test_concurrent_command_id_reuse_with_changed_amount_charges_only_winner(self):
        self.add_fish(9)
        command = str(uuid.uuid4())

        def fire(amount):
            try:
                return ("result", self.service.fire(
                    self.players[0], command, 0.5, 0.5, amount
                ))
            except ShotRejected as exc:
                return ("rejected", str(exc))

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(fire, (4, 7)))

        accepted = [value for kind, value in outcomes if kind == "result"]
        rejected = [value for kind, value in outcomes if kind == "rejected"]
        self.assertEqual(len(accepted), 1)
        self.assertEqual(len(rejected), 1)
        self.assertIn("different request", rejected[0])
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM shot_commands WHERE player_id=%s AND command_id=%s",
                (self.players[0], command),
            )
            self.assertEqual(cur.fetchone()[0], 1)
            cur.execute(
                "SELECT COUNT(*) FROM coin_ledger WHERE user_id=%s AND command_id=%s AND reason='shot_cost'",
                (self.players[0], command),
            )
            self.assertEqual(cur.fetchone()[0], 1)
            cur.execute(
                "SELECT COUNT(*) FROM world_event_outbox WHERE world_id=%s",
                (self.world,),
            )
            self.assertEqual(cur.fetchone()[0], 1)

    def test_concurrent_distinct_shots_cannot_overspend_one_account(self):
        commands = [str(uuid.uuid4()), str(uuid.uuid4())]

        def fire(command):
            return self.service.fire(self.players[0], command, 0.1, 0.1, 30)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(fire, commands))

        self.assertTrue(all(result["ok"] for result in results))
        self.assertEqual(sorted(result["coins"] for result in results), [40, 70])
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT balance FROM coin_accounts WHERE user_id=%s", (self.players[0],))
            self.assertEqual(cur.fetchone()[0], 40)
            cur.execute(
                "SELECT COUNT(*) FROM coin_ledger WHERE user_id=%s AND reason='shot_cost'",
                (self.players[0],),
            )
            self.assertEqual(cur.fetchone()[0], 2)

    def test_concurrent_world_tick_and_shot_keep_ordered_events_without_deadlock(self):
        from threading import Barrier
        from postgres_world_service import PostgresWorldService

        self.add_fish(reward=7)
        world = PostgresWorldService(self.connect, self.world)
        start = Barrier(2)

        def run_tick():
            start.wait(timeout=5)
            return world.tick(0.1)

        def run_shot():
            start.wait(timeout=5)
            return self.service.fire(
                self.players[0], str(uuid.uuid4()), 0.5, 0.5, 2
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            tick_future = pool.submit(run_tick)
            shot_future = pool.submit(run_shot)
            tick_result = tick_future.result(timeout=15)
            shot_result = shot_future.result(timeout=15)

        self.assertEqual(tick_result["sequence"], 1 if tick_result["spawned_fish"] == 0 else 3)
        self.assertTrue(shot_result["ok"])
        self.assertTrue(shot_result["hit"])
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT sequence, event_type FROM world_event_outbox
                   WHERE world_id=%s ORDER BY sequence""",
                (self.world,),
            )
            events = cur.fetchall()
        sequences = [row[0] for row in events]
        self.assertEqual(sequences, list(range(1, len(sequences) + 1)))
        self.assertEqual(len(sequences), len(set(sequences)))
        self.assertIn("fish_moved", [row[1] for row in events])
        self.assertIn("shot_resolved", [row[1] for row in events])

    def test_two_players_cannot_consume_the_same_fish(self):
        self.add_fish(10)

        def fire(player):
            return self.service.fire(player, str(uuid.uuid4()), 0.5, 0.5, 1)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(fire, self.players))

        hit_results = [result for result in results if result["hit"]]
        miss_results = [result for result in results if not result["hit"]]
        self.assertEqual(len(hit_results), 1)
        self.assertEqual(len(miss_results), 1)
        self.assertEqual(hit_results[0]["reward"], 10)
        self.assertEqual(hit_results[0]["coins"], 109)
        self.assertEqual(miss_results[0]["reward"], 0)
        self.assertEqual(miss_results[0]["coins"], 99)

        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM world_fish WHERE world_id=%s", (self.world,))
            self.assertEqual(cur.fetchone()[0], 0)
            cur.execute(
                """SELECT user_id, balance FROM coin_accounts
                   WHERE user_id = ANY(%s) ORDER BY user_id""",
                (self.players,),
            )
            balances = dict(cur.fetchall())
            cur.execute(
                """SELECT user_id, COUNT(*) FROM coin_ledger
                   WHERE user_id = ANY(%s) AND reason='fish_reward'
                   GROUP BY user_id""",
                (self.players,),
            )
            reward_rows = dict(cur.fetchall())
            cur.execute(
                """SELECT sequence, event_type, payload
                   FROM world_event_outbox WHERE world_id=%s ORDER BY sequence""",
                (self.world,),
            )
            events = cur.fetchall()

        self.assertEqual(
            balances,
            {
                self.players[0]: results[0]["coins"],
                self.players[1]: results[1]["coins"],
            },
        )
        self.assertEqual(sum(reward_rows.values()), 1)
        self.assertEqual([row[0] for row in events], [1, 2])
        self.assertTrue(all(row[1] == "shot_resolved" for row in events))
        public_payloads = [row[2] for row in events]
        self.assertEqual(sum(1 for payload in public_payloads if payload["hit"]), 1)
        for payload in public_payloads:
            self.assertNotIn("coins", payload)
            self.assertNotIn("player_id", payload)


    def test_burst_of_twenty_shots_awards_one_fish_once_and_orders_every_event(self):
        self.add_fish(reward=25)
        shots = [
            (self.players[index % len(self.players)], str(uuid.uuid4()))
            for index in range(20)
        ]

        def fire(shot):
            player, command = shot
            return self.service.fire(player, command, 0.5, 0.5, 1)

        with ThreadPoolExecutor(max_workers=20) as pool:
            results = list(pool.map(fire, shots))

        self.assertEqual(sum(1 for result in results if result["hit"]), 1)
        winner = next(result for result in results if result["hit"])
        self.assertEqual(winner["reward"], 25)
        self.assertEqual(sum(result["reward"] for result in results), 25)
        self.assertTrue(all(result["ok"] for result in results))

        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM world_fish WHERE world_id=%s",
                (self.world,),
            )
            self.assertEqual(cur.fetchone()[0], 0)
            cur.execute(
                """SELECT COUNT(*) FROM coin_ledger
                   WHERE user_id = ANY(%s) AND reason='fish_reward'""",
                (self.players,),
            )
            self.assertEqual(cur.fetchone()[0], 1)
            cur.execute(
                """SELECT COUNT(*) FROM coin_ledger
                   WHERE user_id = ANY(%s) AND reason='shot_cost'""",
                (self.players,),
            )
            self.assertEqual(cur.fetchone()[0], 20)
            cur.execute(
                """SELECT sequence, payload->>'hit'
                   FROM world_event_outbox
                   WHERE world_id=%s AND event_type='shot_resolved'
                   ORDER BY sequence""",
                (self.world,),
            )
            events = cur.fetchall()

        self.assertEqual([row[0] for row in events], list(range(1, 21)))
        self.assertEqual(sum(1 for _, hit in events if hit == "true"), 1)

    def test_concurrent_players_can_consume_two_overlapping_fish_without_double_claims(self):
        first_fish = self.add_fish(reward=10, x=0.5, y=0.5, radius=0.08)
        second_fish = self.add_fish(reward=15, x=0.5, y=0.5, radius=0.08)

        def fire(player):
            return self.service.fire(player, str(uuid.uuid4()), 0.5, 0.5, 1)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(fire, self.players))

        self.assertTrue(all(result["ok"] and result["hit"] for result in results))
        self.assertEqual(sorted(result["reward"] for result in results), [10, 15])
        self.assertEqual(len({result["fish_id"] for result in results}), 2)
        self.assertEqual(sorted(result["sequence"] for result in results), [1, 2])

        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM world_fish WHERE world_id=%s AND fish_id = ANY(%s)",
                (self.world, [first_fish, second_fish]),
            )
            self.assertEqual(cur.fetchone()[0], 0)
            cur.execute(
                """SELECT sequence, payload->>'fish_id'
                   FROM world_event_outbox
                   WHERE world_id=%s AND event_type='shot_resolved'
                   ORDER BY sequence""",
                (self.world,),
            )
            events = cur.fetchall()
            self.assertEqual([row[0] for row in events], [1, 2])
            self.assertEqual({row[1] for row in events}, {str(first_fish), str(second_fish)})


class PostgresShotValidationTests(unittest.TestCase):
    def test_account_provisioning_rejects_invalid_identity_and_grant_before_database_access(self):
        def unexpected_database_access():
            raise AssertionError("Invalid onboarding input must be rejected before database access")

        service = PostgresShotService(unexpected_database_access)
        for player_id, username, grant in (
            (0, "", 500),
            (True, "", 500),
            (9_223_372_036_854_775_808, "", 500),
            (123, "x" * 65, 500),
            (123, "", 0),
            (123, "", -1),
            (123, "", True),
        ):
            with self.subTest(player_id=player_id, username=username, grant=grant):
                with self.assertRaises(ShotRejected):
                    service.ensure_player_account(player_id, username, grant)

    def setUp(self):
        def unexpected_database_access():
            raise AssertionError("Invalid requests must be rejected before opening a database connection")
        self.service = PostgresShotService(unexpected_database_access)

    def test_non_positive_player_id_is_rejected(self):
        with self.assertRaises(ShotRejected):
            self.service.fire(0, str(uuid.uuid4()), 0.5, 0.5, 1)

    def test_player_id_above_postgres_bigint_is_rejected(self):
        with self.assertRaises(ShotRejected):
            self.service.fire(9_223_372_036_854_775_808, str(uuid.uuid4()), 0.5, 0.5, 1)

    def test_amount_outside_one_to_fifty_is_rejected(self):
        for amount in (0, 51, True):
            with self.subTest(amount=amount):
                with self.assertRaises(ShotRejected):
                    self.service.fire(123, str(uuid.uuid4()), 0.5, 0.5, amount)

    def test_non_uuid_command_id_is_rejected(self):
        with self.assertRaises(ShotRejected):
            self.service.fire(123, "not-a-uuid", 0.5, 0.5, 1)

    def test_out_of_range_coordinates_are_rejected(self):
        for x, y in ((-0.01, 0.5), (0.5, 1.01), (float("nan"), 0.5), (0.5, float("inf"))):
            with self.subTest(x=x, y=y):
                with self.assertRaises(ShotRejected):
                    self.service.fire(123, str(uuid.uuid4()), x, y, 1)




if __name__ == "__main__":
    unittest.main()
