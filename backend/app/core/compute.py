from __future__ import annotations

import asyncio
import multiprocessing
import os
import threading
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from typing import Any

import psutil

from app.core.logging import get_logger

log = get_logger("compute")
LOOK_EVERY = 1.0
MISSED_LOOK = 10.0


def _leave_with_parent() -> None:
    """A worker of a killed server would otherwise stay in memory for good."""
    parent = multiprocessing.parent_process()
    if parent is not None:
        parent.join()
        os._exit(1)


def _start_worker() -> None:
    threading.Thread(target=_leave_with_parent, daemon=True).start()
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[name] = "1"


class Pulse:
    """Tells a frozen worker from a busy one: a busy one uses processor time."""

    def __init__(self) -> None:
        self.used: dict[int, float] = {}
        self.looked = 0.0
        self.short_since: float | None = None

    def frozen_for(self, workers: list[int], calls: int) -> float:
        """Seconds for which fewer workers moved than there were calls to work on."""
        now = time.monotonic()
        if now - self.looked < LOOK_EVERY:
            return now - self.short_since if self.short_since is not None else 0.0
        late, self.looked = now - self.looked > MISSED_LOOK, now
        used = {pid: _processor_seconds(pid) for pid in workers}
        moved = sum(used[pid] > self.used.get(pid, -1.0) for pid in workers)
        self.used = used
        # After a pause of the server or the computer the count starts again.
        if late or moved >= min(calls, len(workers)):
            self.short_since = None
        elif self.short_since is None:
            self.short_since = now
        return now - self.short_since if self.short_since is not None else 0.0


def _processor_seconds(pid: int) -> float:
    try:
        spent = psutil.Process(pid).cpu_times()
    except psutil.Error:
        return -1.0
    return float(spent.user + spent.system)


class Compute:
    """Runs engine functions in worker processes so the API stays responsive."""

    def __init__(self, workers: int, stall_seconds: float = 45) -> None:
        self.workers = workers
        self.stall_seconds = stall_seconds
        self._pool: ProcessPoolExecutor | None = None
        # The solvers are not safe in several threads of one process.
        self._single: ThreadPoolExecutor | None = None
        self._open = 0
        self._pulse = Pulse()
        self._closed = False

    def pool(self) -> ProcessPoolExecutor | ThreadPoolExecutor:
        if self.workers <= 0:
            self._single = self._single or ThreadPoolExecutor(1, thread_name_prefix="engine")
            return self._single
        if self._pool is None:
            self._pool = ProcessPoolExecutor(max_workers=self.workers, initializer=_start_worker)
            self._pulse = Pulse()
        return self._pool

    async def call(self, func: Callable[..., Any], *args: Any) -> Any:
        """Engine functions have no side effects, so a call lost with its worker is made once more."""
        if self.workers <= 0:
            return await asyncio.get_running_loop().run_in_executor(self.pool(), func, *args)
        try:
            return await self._attempt(func, *args)
        except BrokenProcessPool:
            if self._closed:
                raise
            log.warning("engine_call_repeated", function=func.__name__)
            return await self._attempt(func, *args)

    async def _attempt(self, func: Callable[..., Any], *args: Any) -> Any:
        pool = self.pool()
        assert isinstance(pool, ProcessPoolExecutor)
        self._open += 1
        future: asyncio.Future[Any] | None = None
        try:
            future = asyncio.wrap_future(pool.submit(func, *args))
            while True:
                done, _ = await asyncio.wait({future}, timeout=min(1.0, self.stall_seconds))
                if done and not future.cancelled():
                    return future.result()
                if pool is self._pool and self._pulse.frozen_for(list(pool._processes or {}), self._open) > (
                    self.stall_seconds
                ):
                    log.error("engine_workers_stalled", seconds=self.stall_seconds)
                    self._drop()
                if pool is not self._pool:
                    raise BrokenProcessPool("the engine workers were replaced")
        except BrokenProcessPool:
            if pool is self._pool:
                self._drop()
            raise
        finally:
            self._open -= 1
            if future is not None:
                future.cancel()

    async def map(self, func: Callable[..., Any], jobs: list[tuple[Any, ...]]) -> list[Any]:
        return list(await asyncio.gather(*(self.call(func, *job) for job in jobs)))

    def _drop(self) -> None:
        """Python waits for its workers on exit, so a stuck one has to be killed."""
        pool, self._pool = self._pool, None
        if pool is not None:
            workers = list((pool._processes or {}).values())
            pool.shutdown(wait=False, cancel_futures=True)
            for worker in workers:
                worker.kill()

    def close(self) -> None:
        self._closed = True
        if self._single is not None:
            self._single.shutdown(wait=False, cancel_futures=True)
            self._single = None
        self._drop()
