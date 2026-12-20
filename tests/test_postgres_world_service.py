"""PostgreSQL integration tests for shared-world movement and snapshots."""
import os
import unittest
import uuid

import psycopg

from postgres_world_service import PostgresWorldService, WorldTickRejected


DATABASE_URL = os.getenv("TEST_DATABASE_URL")


class WorldEntitySpawnUnitTests(unittest.TestCase):
    def test_wave_formations_keep_distinct_bounded_spacing(self):
        from postgres_world_service import _wave_positions

        line = _wave_positions(2, 0.5, "line")
        fan = _wave_positions(2, 0.5, "fan")
        wide = _wave_positions(2, 0.5, "wide")
        self.assertAlmostEqual(line[1] - line[0], 0.07)
        self.assertAlmostEqual(fan[1] - fan[0], 0.07)
        self.assertAlmostEqual(wide[1] - wide[0], 0.16)
        self.assertTrue(all(0.08 <= point <= 0.92 for point in wide))

    def test_four_fish_can_form_a_spaced_arcade_wave(self):
        from postgres_world_service import _wave_positions, _wave_drift

        for pattern in ("line", "fan", "wide", "sweep"):
            positions = _wave_positions(4, 0.5, pattern)
            self.assertEqual(len(positions), 4)
            self.assertTrue(all(0.08 <= point <= 0.92 for point in positions))
            drifts = [_wave_drift(0, index, 4, pattern) for index in range(4)]
            self.assertTrue(all(abs(value) <= 0.054 for value in drifts))
            if pattern == "sweep":
                self.assertLess(drifts[0], 0)
                self.assertGreater(drifts[-1], 0)
                self.assertAlmostEqual(sum(drifts), 0.0)

    def test_sweep_wave_assigns_opposite_lateral_drift(self):
        from postgres_world_service import _wave_drift

        for edge in range(4):
            first = _wave_drift(edge, 0, 2, "sweep")
            second = _wave_drift(edge, 1, 2, "sweep")
            self.assertLess(first, 0)
            self.assertGreater(second, 0)
            self.assertAlmostEqual(first, -second)
        self.assertEqual(_wave_drift(0, 0, 2, "line"), 0.0)

    def test_sweep_wave_rejects_invalid_member_index(self):
        from postgres_world_service import _wave_drift

        with self.assertRaises(ValueError):
            _wave_drift(0, 4, 4, "sweep")

    def test_wave_formation_rejects_unknown_pattern(self):
        from postgres_world_service import _wave_positions

        with self.assertRaises(ValueError):
            _wave_positions(4, 0.5, "spiral")

    def test_spawn_can_enter_from_all_four_edges(self):
        from unittest.mock import patch
        from postgres_world_service import _new_entity

        expected = (
            (0.0, 0.5, 1, 0),
            (1.0, 0.5, -1, 0),
            (0.5, 0.0, 0, 1),
            (0.5, 1.0, 0, -1),
        )
        for edge, (expected_x, expected_y, vx_sign, vy_sign) in enumerate(expected):
            # roll=0 selects ordinary fish; edge selects its entry side;
            # speed=0.025, drift=0, and along-edge coordinate=0.5.
            with self.subTest(edge=edge), patch(
                "postgres_world_service.secrets.randbelow",
                side_effect=[0, edge, 0, 40, 4200, 0],
            ):
                entity = _new_entity()
            self.assertEqual(entity["x"], expected_x)
            self.assertEqual(entity["y"], expected_y)
            self.assertEqual((entity["vx"] > 0) - (entity["vx"] < 0), vx_sign)
            self.assertEqual((entity["vy"] > 0) - (entity["vy"] < 0), vy_sign)
            self.assertEqual(entity["entity_type"], "fish")

    def test_spawn_velocities_are_bounded_and_point_inward_from_every_edge(self):
        from unittest.mock import patch
        from postgres_world_service import _new_entity

        for edge in range(4):
            for speed_roll, expected_speed in ((0, 0.025), (35, 0.060)):
                for drift_roll, expected_drift in ((0, -0.04), (80, 0.04)):
                    with self.subTest(
                        edge=edge, speed=expected_speed, drift=expected_drift
                    ), patch(
                        "postgres_world_service.secrets.randbelow",
                        side_effect=[0, edge, speed_roll, drift_roll, 4200, 0],
                    ):
                        entity = _new_entity()

                    self.assertLessEqual(abs(entity["vx"]), 0.1)
                    self.assertLessEqual(abs(entity["vy"]), 0.1)
                    if edge == 0:
                        self.assertEqual(entity["x"], 0.0)
                        self.assertAlmostEqual(entity["vx"], expected_speed)
                        self.assertAlmostEqual(entity["vy"], expected_drift)
                    elif edge == 1:
                        self.assertEqual(entity["x"], 1.0)
                        self.assertAlmostEqual(entity["vx"], -expected_speed)
                        self.assertAlmostEqual(entity["vy"], expected_drift)
                    elif edge == 2:
                        self.assertEqual(entity["y"], 0.0)
                        self.assertAlmostEqual(entity["vx"], expected_drift)
                        self.assertAlmostEqual(entity["vy"], expected_speed)
                    else:
                        self.assertEqual(entity["y"], 1.0)
                        self.assertAlmostEqual(entity["vx"], expected_drift)
                        self.assertAlmostEqual(entity["vy"], -expected_speed)

    def test_ordinary_fish_virtual_coin_reward_spans_one_to_one_thousand(self):
        from unittest.mock import patch
        from postgres_world_service import _new_entity

        for reward_roll, expected_reward in ((0, 1), (999, 1000)):
            with self.subTest(expected_reward=expected_reward), patch(
                "postgres_world_service.secrets.randbelow",
                side_effect=[0, 0, 0, 40, 4200, reward_roll],
            ):
                entity = _new_entity()
            self.assertEqual(entity["entity_type"], "fish")
            self.assertEqual(entity["reward"], expected_reward)

    def test_ordinary_scorpion_spawns_with_120_virtual_coin_reward(self):
        from unittest.mock import patch
        from postgres_world_service import _new_entity

        with patch(
            "postgres_world_service.secrets.randbelow",
            side_effect=[88, 0, 0, 40, 4200, 0],
        ):
            entity = _new_entity()
        self.assertEqual(entity["entity_type"], "scorpion")
        self.assertEqual(entity["reward"], 120)

    def test_strong_scorpion_spawns_with_zero_stored_reward(self):
        from unittest.mock import patch
        from postgres_world_service import _new_entity

        with patch(
            "postgres_world_service.secrets.randbelow",
            side_effect=[91, 0, 0, 40, 4200, 0],
        ):
            entity = _new_entity()
        self.assertEqual(entity["entity_type"], "strong_scorpion")
        self.assertEqual(entity["reward"], 0)
        self.assertEqual(entity["radius"], 0.055)

    def test_entity_classes_have_distinct_bounded_movement_speeds(self):
        from unittest.mock import patch
        from postgres_world_service import _new_entity

        profiles = (
            (0, "fish", 0.060),
            (77, "shark", 0.080),
            (91, "strong_scorpion", 0.065),
            (94, "bomb", 0.0355),
        )
        for profile_roll, expected_kind, expected_speed in profiles:
            with self.subTest(kind=expected_kind), patch(
                "postgres_world_service.secrets.randbelow",
                side_effect=[profile_roll, 0, 35, 40, 4200, 0],
            ):
                entity = _new_entity()
            self.assertEqual(entity["entity_type"], expected_kind)
            self.assertAlmostEqual(entity["vx"], expected_speed)
            self.assertLessEqual(abs(entity["vx"]), 0.1)
            self.assertLessEqual(abs(entity["vy"]), 0.1)

    def test_shark_virtual_coin_reward_uses_easy_medium_and_hard_tiers(self):
        from unittest.mock import patch
        from postgres_world_service import _new_entity

        tiers = (
            (77, 0, 30, 0.050, "easy"),
            (77, 50, 80, 0.050, "easy"),
            (81, 0, 100, 0.060, "medium"),
            (81, 100, 200, 0.060, "medium"),
            (84, 0, 250, 0.075, "hard"),
            (84, 150, 400, 0.075, "hard"),
        )
        for profile_roll, reward_roll, expected_reward, expected_radius, label in tiers:
            with self.subTest(tier=label, reward=expected_reward), patch(
                "postgres_world_service.secrets.randbelow",
                side_effect=[profile_roll, 0, 0, 40, 4200, reward_roll],
            ):
                entity = _new_entity()
            self.assertEqual(entity["entity_type"], "shark")
            self.assertEqual(entity["reward"], expected_reward)
            self.assertEqual(entity["radius"], expected_radius)


    def test_wave_entities_share_an_entry_edge_and_use_staggered_positions(self):
        from unittest.mock import patch
        from postgres_world_service import _new_entity

        entities = []
        for along_edge in (0.30, 0.37):
            with patch(
                "postgres_world_service.secrets.randbelow",
                side_effect=[0, 0, 40, 4200, 0],
            ):
                entities.append(_new_entity(spawn_edge=2, along_edge=along_edge))

        self.assertEqual([entity["x"] for entity in entities], [0.30, 0.37])
        self.assertEqual([entity["y"] for entity in entities], [0.0, 0.0])
        self.assertTrue(all(entity["vy"] > 0 for entity in entities))
        self.assertEqual(entities[0]["entity_type"], "fish")
        self.assertEqual(entities[1]["entity_type"], "fish")

    def test_wave_positions_support_line_and_fan_formations(self):
        from postgres_world_service import _wave_positions

        line = _wave_positions(2, 0.40, "line")
        fan = _wave_positions(2, 0.40, "fan")
        single = _wave_positions(1, 0.40, "fan")
        for actual, expected in zip(line, (0.40, 0.47)):
            self.assertAlmostEqual(actual, expected)
        for actual, expected in zip(fan, (0.365, 0.435)):
            self.assertAlmostEqual(actual, expected)
        self.assertAlmostEqual(single[0], 0.40)
        self.assertTrue(all(0.08 <= position <= 0.92 for position in _wave_positions(2, 0.90, "fan")))

    def test_wave_positions_reject_invalid_patterns_and_sizes(self):
        from postgres_world_service import _wave_positions

        with self.assertRaisesRegex(ValueError, "invalid_wave_size"):
            _wave_positions(0, 0.5)
        with self.assertRaisesRegex(ValueError, "invalid_wave_pattern"):
            _wave_positions(2, 0.5, "circle")

    def test_wave_spawn_parameters_are_bounded(self):
        from postgres_world_service import _new_entity

        with self.assertRaisesRegex(ValueError, "invalid_spawn_edge"):
            _new_entity(spawn_edge=4, along_edge=0.5)
        with self.assertRaisesRegex(ValueError, "invalid_spawn_position"):
            _new_entity(spawn_edge=0, along_edge=0.01)


class SnapshotTransactionUnitTests(unittest.TestCase):
    def test_snapshot_starts_repeatable_read_read_only_before_any_select(self):
        from unittest.mock import MagicMock

        class Cursor:
            def __init__(self):
                self.statements = []
                self.current = None

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def execute(self, statement, params=None):
                self.statements.append(statement.strip())
                self.current = statement.strip()

            def fetchone(self):
                if self.current.startswith("SELECT sequence"):
                    return (7,)
                return None

            def fetchall(self):
                return [("fish-1", "fish", 0.2, 0.3, 0.01, 0.0, 0.035, 5)]

        cursor = Cursor()
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.__exit__.return_value = False
        connection.cursor.return_value = cursor
        service = PostgresWorldService(lambda: connection, "snapshot-test")

        snapshot = service.snapshot()

        self.assertEqual(
            cursor.statements[0],
            "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY",
        )
        self.assertTrue(cursor.statements[1].startswith("SELECT sequence"))
        self.assertEqual(snapshot["sequence"], 7)
        self.assertEqual([fish["fish_id"] for fish in snapshot["fish"]], ["fish-1"])


class PostgresWorldServiceTests(unittest.TestCase):
    def setUp(self):
        self.world = "world-test-" + str(uuid.uuid4())
        self.fish_ids = []
        self.connect = lambda: psycopg.connect(DATABASE_URL)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("INSERT INTO game_worlds(world_id) VALUES (%s)", (self.world,))
        self.service = PostgresWorldService(self.connect, self.world)

    def tearDown(self):
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM world_event_outbox WHERE world_id=%s", (self.world,))
            cur.execute("DELETE FROM world_fish WHERE world_id=%s", (self.world,))
            cur.execute("DELETE FROM game_worlds WHERE world_id=%s", (self.world,))

    def add_fish(self, x, y, vx, vy, entity_type="fish", reward=3):
        fish_id = uuid.uuid4()
        self.fish_ids.append(fish_id)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """INSERT INTO world_fish
                   (world_id,fish_id,entity_type,x,y,vx,vy,radius,reward)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,0.05,%s)""",
                (self.world, fish_id, entity_type, x, y, vx, vy, reward),
            )
        return fish_id

    def test_tick_moves_fish_continuously_without_wrapping(self):
        self.add_fish(0.9, 0.1, 0.1, -0.1)
        self.add_fish(0.2, 0.8, -0.1, 0.1)
        result = self.service.tick(1.0)
        self.assertEqual(result["moved_fish"], 2)
        self.assertEqual(result["sequence"], 1)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT event_type, payload FROM world_event_outbox WHERE world_id=%s",
                (self.world,),
            )
            event_type, payload = cur.fetchone()
            self.assertEqual(event_type, "fish_moved")
            self.assertEqual(payload["dt"], 1.0)
            self.assertEqual(payload["moved_fish"], 2)
        state = self.service.snapshot()
        self.assertEqual(len(state["fish"]), 2)
        positions = sorted((round(fish["x"], 6), round(fish["y"], 6)) for fish in state["fish"])
        self.assertEqual(positions, [(0.1, 0.9), (1.0, 0.0)])

    def test_fish_that_swim_beyond_the_ocean_are_removed(self):
        escaped_id = self.add_fish(0.95, 0.5, 0.2, 0.0)
        survivor_id = self.add_fish(0.4, 0.5, 0.0, 0.0)
        result = self.service.tick(1.0)
        self.assertEqual(result["removed_fish"], 1)
        state = self.service.snapshot()
        self.assertEqual([fish["fish_id"] for fish in state["fish"]], [str(survivor_id)])
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT event_type, payload FROM world_event_outbox WHERE world_id=%s ORDER BY sequence",
                (self.world,),
            )
            events = cur.fetchall()
        self.assertEqual([event[0] for event in events], ["fish_moved", "fish_removed"])
        self.assertEqual(events[1][1]["fish_ids"], [str(escaped_id)])

    def test_empty_world_tick_advances_sequence(self):
        result = self.service.tick(0.1)
        self.assertEqual(result["moved_fish"], 0)
        self.assertEqual(result["spawned_fish"], 4)
        self.assertEqual(result["removed_fish"], 0)
        self.assertEqual(result["sequence"], 2)
        state = self.service.snapshot()
        self.assertEqual(len(state["fish"]), 4)
        self.assertTrue(all(f["kind"] in {"fish", "golden_fish", "shark", "scorpion", "strong_scorpion", "bomb"} for f in state["fish"]))
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT payload FROM world_event_outbox WHERE world_id=%s AND event_type='fish_spawned'",
                (self.world,),
            )
            entities = cur.fetchone()[0]["entities"]
        entry_edges = set()
        for entity in entities:
            if entity["x"] == 0:
                entry_edges.add("left")
            elif entity["x"] == 1:
                entry_edges.add("right")
            elif entity["y"] == 0:
                entry_edges.add("top")
            elif entity["y"] == 1:
                entry_edges.add("bottom")
        self.assertEqual(entry_edges, {"left", "right", "top", "bottom"})
        for fish in state["fish"]:
            if fish["kind"] == "shark":
                self.assertGreaterEqual(fish["reward"], 30)
                self.assertLessEqual(fish["reward"], 400)
            elif fish["kind"] == "scorpion":
                self.assertEqual(fish["reward"], 120)
            elif fish["kind"] == "bomb":
                self.assertEqual(fish["reward"], 780)
            elif fish["kind"] == "golden_fish":
                self.assertEqual(fish["reward"], 80)

    def test_world_population_is_capped_and_spawn_rate_is_bounded(self):
        first = self.service.tick(0.1)
        second = self.service.tick(0.1)
        self.assertEqual(first["spawned_fish"], 4)
        self.assertEqual(second["spawned_fish"], 0)
        state = self.service.snapshot()
        self.assertEqual(len(state["fish"]), 4)

    def test_hard_population_cap_prevents_spawning_more_entities(self):
        for index in range(24):
            self.add_fish(index / 24, 0.5, 0.0, 0.0)
        result = self.service.tick(0.1)
        self.assertEqual(result["moved_fish"], 24)
        self.assertEqual(result["spawned_fish"], 0)
        self.assertEqual(len(self.service.snapshot()["fish"]), 24)

    def test_expired_entities_emit_ordered_remove_then_spawn_events(self):
        old_ids = [self.add_fish(0.2, 0.4, 0.0, 0.0) for _ in range(2)]
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """UPDATE world_fish SET spawned_at = NOW() - INTERVAL '60 seconds'
                   WHERE world_id = %s""",
                (self.world,),
            )
        result = self.service.tick(0.1)
        self.assertEqual(result["removed_fish"], 2)
        self.assertEqual(result["spawned_fish"], 4)
        self.assertEqual(result["sequence"], 3)
        state = self.service.snapshot()
        self.assertEqual(len(state["fish"]), 4)
        self.assertTrue(all(f["fish_id"] not in {str(item) for item in old_ids} for f in state["fish"]))
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT sequence, event_type, payload
                   FROM world_event_outbox WHERE world_id = %s ORDER BY sequence""",
                (self.world,),
            )
            events = cur.fetchall()
        self.assertEqual([row[0] for row in events], [1, 2, 3])
        self.assertEqual([row[1] for row in events], ["fish_moved", "fish_removed", "fish_spawned"])
        self.assertEqual(set(events[1][2]["fish_ids"]), {str(item) for item in old_ids})
        self.assertEqual(len(events[2][2]["entities"]), 4)

    def test_snapshot_is_sorted_and_includes_shared_sequence(self):
        second = self.add_fish(0.3, 0.4, 0.0, 0.0)
        first = self.add_fish(0.6, 0.7, 0.0, 0.0)
        state = self.service.snapshot()
        self.assertEqual(state["sequence"], 0)
        self.assertEqual([f["fish_id"] for f in state["fish"]], sorted([str(first), str(second)]))
        self.assertTrue(all(f["kind"] == "fish" for f in state["fish"]))

    def test_database_enforces_arcade_reward_profile(self):
        invalid_profiles = (
            ("fish", 0),
            ("fish", 1001),
            ("golden_fish", 79),
            ("golden_fish", 81),
            ("shark", 0),
            ("shark", 1),
            ("shark", 401),
            ("scorpion", 1),
            ("bomb", 1),
        )
        for entity_type, reward in invalid_profiles:
            with self.subTest(entity_type=entity_type, reward=reward):
                with self.assertRaises(psycopg.errors.CheckViolation):
                    with self.connect() as conn, conn.cursor() as cur:
                        cur.execute(
                            """INSERT INTO world_fish
                               (world_id, fish_id, entity_type, x, y, vx, vy, radius, reward)
                               VALUES (%s, %s, %s, 0.5, 0.5, 0, 0, 0.035, %s)""",
                            (self.world, uuid.uuid4(), entity_type, reward),
                        )

        # All valid boundaries remain insertable, including the 80-coin golden fish.
        for entity_type, reward in (("fish", 1), ("fish", 1000),
                                    ("golden_fish", 80), ("shark", 30),
                                    ("shark", 400), ("scorpion", 120),
                                    ("strong_scorpion", 0), ("bomb", 780)):
            with self.subTest(valid_entity_type=entity_type, reward=reward):
                self.add_fish(0.5, 0.5, 0, 0, entity_type, reward)

    def test_invalid_tick_duration_rejected_before_database_access(self):
        service = PostgresWorldService(lambda: self.fail("database must not be opened"), self.world)
        for value in (0, -0.1, 1.01, True, float("nan"), float("inf")):
            with self.subTest(value=value):
                with self.assertRaises(WorldTickRejected):
                    service.tick(value)


if __name__ == "__main__":
    unittest.main()
