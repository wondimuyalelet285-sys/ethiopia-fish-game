"""Unit tests for the dedicated transactional outbox worker."""
import asyncio
import unittest

from postgres_outbox_worker import PostgresOutboxWorker


class FakeDispatcher:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    async def dispatch_once(self):
        self.calls += 1
        outcome = self.outcomes.pop(0) if self.outcomes else {"claimed": 0}
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class PostgresOutboxWorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_stops_after_stop_event(self):
        dispatcher = FakeDispatcher([{"claimed": 0}])
        worker = PostgresOutboxWorker(dispatcher, poll_interval=0.05)
        stop = asyncio.Event()
        task = asyncio.create_task(worker.run(stop))
        await asyncio.sleep(0.01)
        stop.set()
        await asyncio.wait_for(task, timeout=0.5)
        self.assertGreaterEqual(dispatcher.calls, 1)

    async def test_continues_after_dispatch_error(self):
        dispatcher = FakeDispatcher([
            ConnectionError("sensitive endpoint must not be logged"),
            {"claimed": 1, "published": 1, "failed": 0},
            {"claimed": 0, "published": 0, "failed": 0},
        ])
        worker = PostgresOutboxWorker(
            dispatcher, poll_interval=0.05, error_backoff=0.1,
            max_error_backoff=0.2,
        )
        stop = asyncio.Event()
        task = asyncio.create_task(worker.run(stop))
        for _ in range(30):
            if dispatcher.calls >= 3:
                break
            await asyncio.sleep(0.01)
        stop.set()
        await asyncio.wait_for(task, timeout=0.5)
        self.assertGreaterEqual(dispatcher.calls, 3)

    async def test_rejects_invalid_intervals(self):
        dispatcher = FakeDispatcher([])
        for kwargs in (
            {"poll_interval": 0},
            {"error_backoff": 0},
            {"error_backoff": 5, "max_error_backoff": 2},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                PostgresOutboxWorker(dispatcher, **kwargs)

    async def test_requires_dispatcher_contract(self):
        with self.assertRaises(ValueError):
            PostgresOutboxWorker(object())


if __name__ == "__main__":
    unittest.main()
