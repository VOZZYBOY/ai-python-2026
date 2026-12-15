import asyncio
import unittest

from labcheck.runner import QueueFull, Scheduler


class RunnerTests(unittest.IsolatedAsyncioTestCase):
    async def test_bounds_and_cancel(self):
        pool = Scheduler(3, 17)
        self.addAsyncCleanup(pool.close)
        ready, release = asyncio.Event(), asyncio.Event()
        started = []
        active = set()
        cancelled = []

        async def operation(k):
            started.append(k)
            active.add(k)
            try:
                self.assertLessEqual(len(active), 3)
                if len(active) == 3:
                    ready.set()
                await release.wait()
            finally:
                active.remove(k)

        for i in range(20):
            pool.submit(i, lambda i=i: operation(i), lambda i=i: cancelled.append(i))
        await asyncio.wait_for(ready.wait(), 2)
        with self.assertRaises(QueueFull):
            pool.submit(20, lambda: operation(20), lambda: None)
        pool.cancel(19)
        pool.cancel(0)
        release.set()
        await asyncio.wait_for(pool.idle.wait(), 2)
        self.assertCountEqual(cancelled, [0, 19])
        self.assertEqual(len(started), 19)
        self.assertFalse(active or pool.failures)

    async def test_timeout_and_error(self):
        pool = Scheduler(timeout=0.03)
        self.addAsyncCleanup(pool.close)

        async def hang():
            await asyncio.Event().wait()

        with self.assertRaises(TimeoutError):
            await pool.invoke(hang)
        with self.assertRaises(ZeroDivisionError):
            await pool.invoke(lambda: 1 / 0)
        self.assertEqual(await pool.invoke(sum, [1, 2]), 3)
