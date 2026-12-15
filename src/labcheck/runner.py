"""Ограничение очереди и числа активных операций в одном процессе."""

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class AnalysisJob:
    job_id: str
    submission_id: str
    submission_hash: str
    analyzer_id: str
    config_hash: str
    idempotency_key: str
    created_at: str
    updated_at: str
    status: str = "queued"
    attempt_no: int = 0


class QueueFull(Exception):
    pass


class Scheduler:
    def __init__(
        self, concurrency_limit: int = 3, queue_limit: int = 20, timeout: float = 5
    ):
        if concurrency_limit < 1 or queue_limit < 0 or timeout <= 0:
            raise ValueError("limits")
        self.limit = concurrency_limit
        self.capacity = queue_limit
        self.timeout = timeout
        self.pool = ThreadPoolExecutor(max_workers=self.limit)
        self.queue = deque()
        self.active = {}
        self.idle = asyncio.Event()
        self.idle.set()
        self.closed = False
        self.failures = []

    @property
    def full(self) -> bool:
        return self.closed or (
            len(self.active) >= self.limit and len(self.queue) >= self.capacity
        )

    def submit(
        self,
        key: str,
        operation: Callable[[], Awaitable],
        cancelled: Callable[[], None],
    ) -> None:
        if self.full:
            raise QueueFull
        if key in self.active or any(item[0] == key for item in self.queue):
            raise ValueError("duplicate")
        self.idle.clear()
        self.queue.append((key, operation, cancelled))
        self._pump()

    def _pump(self):
        while self.queue and len(self.active) < self.limit and not self.closed:
            key, operation, callback = self.queue.popleft()
            task = asyncio.create_task(operation())
            self.active[key] = task
            task.add_done_callback(lambda t, k=key, cb=callback: self._finish(k, t, cb))
        if not self.queue and not self.active:
            self.idle.set()

    def _finish(self, key, task, cancelled):
        del self.active[key]
        try:
            if task.cancelled():
                cancelled()
            elif task.exception():
                self.failures.append((key, type(task.exception()).__name__))
        finally:
            self._pump()

    def cancel(self, key: str) -> bool:
        if key in self.active:
            return self.active[key].cancel()
        for entry in self.queue:
            if entry[0] == key:
                self.queue.remove(entry)
                entry[2]()
                self._pump()
                return True
        return False

    async def invoke(self, adapter: Callable, *args):
        async with asyncio.timeout(self.timeout):
            if asyncio.iscoroutinefunction(adapter):
                return await adapter(*args)
            return await asyncio.get_running_loop().run_in_executor(
                self.pool, adapter, *args
            )

    async def close(self) -> None:
        self.closed = True
        for key in list(self.active) + [e[0] for e in self.queue]:
            self.cancel(key)
        await self.idle.wait()
        await asyncio.to_thread(self.pool.shutdown, wait=True, cancel_futures=True)
