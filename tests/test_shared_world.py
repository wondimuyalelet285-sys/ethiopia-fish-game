import unittest
from concurrent.futures import ThreadPoolExecutor

from shared_world import Fish, SharedWorld


class SharedWorldTests(unittest.TestCase):
    def setUp(self):
        self.world = SharedWorld()
        self.world.set_balance(101, 20)
        self.world.set_balance(202, 20)
        self.world.add_fish(Fish("fish-1", 10, 10, 1, 0, 3, 5))

    def test_players_see_same_world(self):
        first = self.world.snapshot()
        self.assertEqual(first["world_id"], "ethiopia-public-ocean")
        self.assertEqual(first["fish"][0]["entity_id"], "fish-1")
        self.assertEqual(self.world.snapshot()["sequence"], first["sequence"])

    def test_added_fish_is_not_mutable_through_original_reference(self):
        fish = Fish("protected-fish", 4, 5, 1, 0, 2, 7)
        self.world.add_fish(fish)
        fish.x = 999
        state = self.world.snapshot()
        protected = next(item for item in state["fish"] if item["entity_id"] == "protected-fish")
        self.assertEqual(protected["x"], 4)

    def test_tick_moves_shared_fish_and_advances_sequence(self):
        before = self.world.snapshot()["sequence"]
        self.world.tick(0.5)
        state = self.world.snapshot()
        self.assertEqual(state["fish"][0]["x"], 10.5)
        self.assertEqual(state["sequence"], before + 1)

    def test_server_resolves_hit_and_consumes_fish_once(self):
        result = self.world.fire(101, "shot-a", 10, 10, 2)
        self.assertTrue(result.hit)
        self.assertEqual(result.entity_id, "fish-1")
        self.assertEqual(result.balance, 23)
        self.assertEqual(self.world.snapshot()["fish"], [])

        other = self.world.fire(202, "shot-b", 10, 10, 2)
        self.assertFalse(other.hit)
        self.assertEqual(other.reward, 0)

    def test_duplicate_shot_is_idempotent(self):
        first = self.world.fire(101, "retry-me", 10, 10, 2)
        second = self.world.fire(101, "retry-me", 10, 10, 2)
        self.assertEqual(first, second)
        self.assertEqual(second.balance, 23)

    def test_same_shot_retried_concurrently_is_charged_once(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [
                pool.submit(self.world.fire, 101, "same-concurrent-shot", 100, 100, 2)
                for _ in range(8)
            ]
            results = [future.result() for future in futures]

        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(results[0].debit, 2)
        self.assertEqual(results[0].balance, 18)

    def test_two_players_cannot_claim_same_fish_concurrently(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.world.fire, 101, "parallel-a", 10, 10, 2)
            second = pool.submit(self.world.fire, 202, "parallel-b", 10, 10, 2)
            results = [first.result(), second.result()]

        self.assertEqual(sum(result.hit for result in results), 1)
        self.assertEqual(sum(result.reward for result in results), 5)
        self.assertEqual(self.world.snapshot()["fish"], [])

    def test_insufficient_balance_does_not_debit(self):
        self.world.set_balance(303, 0)
        result = self.world.fire(303, "no-coins", 10, 10, 1)
        self.assertFalse(result.accepted)
        self.assertEqual(result.balance, 0)
        self.assertEqual(self.world.snapshot()["fish"][0]["entity_id"], "fish-1")

    def test_rejects_invalid_amount(self):
        with self.assertRaises(ValueError):
            self.world.fire(101, "bad-amount", 10, 10, 51)

    def test_fish_cannot_be_added_twice(self):
        with self.assertRaises(ValueError):
            self.world.add_fish(Fish("fish-1", 0, 0, 0, 0, 2, 1))


if __name__ == "__main__":
    unittest.main()
