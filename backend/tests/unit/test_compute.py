import asyncio
import os
import subprocess
import sys
import time
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

import psutil
import pytest
import structlog

from app.core.compute import Compute
from app.core.settings import BACKEND_ROOT

SERVER = """
import asyncio, os, sys, time
sys.path[:0] = sys.argv[1:]
from app.core.compute import Compute
if __name__ == "__main__":
    compute = Compute(1)
    print(asyncio.run(compute.call(os.getpid)), flush=True)
    time.sleep(60)
"""


def alive(pid: int) -> bool:
    listing = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
    return str(pid) in listing.split()


@pytest.mark.skipif(sys.platform != "win32", reason="uses the Windows process list")
def test_workers_leave_when_the_server_is_killed(tmp_path):
    script = tmp_path / "server.py"
    script.write_text(SERVER, encoding="utf-8")
    server = subprocess.Popen(
        [sys._base_executable, str(script), str(BACKEND_ROOT), str(Path(structlog.__file__).parents[1])],
        stdout=subprocess.PIPE,
        text=True,
    )
    worker = 0
    try:
        worker = int(server.stdout.readline())
        assert alive(worker)
        server.kill()
        server.wait()
        end = time.monotonic() + 15
        while alive(worker) and time.monotonic() < end:
            time.sleep(0.2)
        assert not alive(worker)
    finally:
        server.kill()
        if worker and alive(worker):
            subprocess.run(["taskkill", "/F", "/PID", str(worker)], capture_output=True)


def freeze_once(marker: str) -> str:
    if not os.path.exists(marker):
        open(marker, "w").close()
        time.sleep(120)
    return "done"


def die_once(marker: str) -> str:
    if not os.path.exists(marker):
        open(marker, "w").close()
        os._exit(3)
    return "done"


def always_die() -> None:
    os._exit(3)


@pytest.mark.parametrize("fault", [freeze_once, die_once])
def test_lost_calls_are_made_again_on_new_workers(tmp_path, fault):
    compute = Compute(2, stall_seconds=6)
    try:
        begun = time.monotonic()
        (tmp_path / "good").touch()
        jobs = [(str(tmp_path / "bad"),), (str(tmp_path / "good"),)]
        assert asyncio.run(compute.map(fault, jobs)) == ["done", "done"]
        assert time.monotonic() - begun < 60
    finally:
        compute.close()


def test_a_call_that_always_kills_its_worker_is_reported():
    compute = Compute(1)
    try:
        with pytest.raises(BrokenProcessPool):
            asyncio.run(compute.call(always_die))
        assert asyncio.run(compute.call(os.getpid)) > 0
    finally:
        compute.close()


@pytest.mark.skipif(sys.platform != "win32", reason="uses the Windows process list")
def test_close_ends_a_busy_worker():
    compute = Compute(1)
    worker = asyncio.run(compute.call(os.getpid))
    compute.pool().submit(time.sleep, 120)
    compute.close()
    end = time.monotonic() + 10
    while alive(worker) and time.monotonic() < end:
        time.sleep(0.2)
    assert not alive(worker)


def work_for(seconds: float) -> int:
    end = time.process_time() + seconds
    while time.process_time() < end:
        sum(range(1000))
    return os.getpid()


def test_a_long_call_that_works_is_left_alone():
    compute = Compute(1, stall_seconds=2)
    try:
        worker = asyncio.run(compute.call(os.getpid))
        assert asyncio.run(compute.call(work_for, 7.0)) == worker
    finally:
        compute.close()


@pytest.mark.parametrize("frozen", [1, 2])
def test_suspended_workers_are_replaced_while_others_work(frozen):
    """Suspending stops a worker inside the system, as in the freezes that were seen."""
    compute = Compute(2, stall_seconds=4)

    async def scenario() -> list[int]:
        calls = [asyncio.create_task(compute.call(work_for, 12.0)) for _ in range(2)]
        await asyncio.sleep(4)
        workers = list(compute.pool()._processes)
        for pid in workers[:frozen]:
            psutil.Process(pid).suspend()
        begun = time.monotonic()
        while compute._pool is not None and list(compute._pool._processes or {}) == workers:
            await asyncio.sleep(0.1)
            assert time.monotonic() - begun < 11
        found = await asyncio.gather(*calls)
        assert not set(found) & set(workers) and not any(alive(pid) for pid in workers)
        return found

    try:
        assert len(asyncio.run(scenario())) == 2
    finally:
        compute.close()
