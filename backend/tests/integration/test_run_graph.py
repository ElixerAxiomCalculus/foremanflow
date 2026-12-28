import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app.contracts import RunState
from app.control.m01_orchestrator.service import RunService
from tests.conftest import make_profile
from tests.doubles import FakeOllama

BACKEND = Path(__file__).resolve().parents[2]
APPROVE = {"decision": "approve", "edits": {}, "actor": "tester", "note": ""}


def start(services):
    services.store.add([make_profile()])
    service = RunService(services)
    service.start()
    return service, service.create(RunState(company_id="co1", synthetic=True, offline=True))


def finish(service, run_id):
    gates = []
    state = service.wait(run_id)
    while state.status == "waiting":
        gates.append(state.pending_gate)
        service.approve(run_id, state.pending_gate, APPROVE)
        state = service.wait(run_id)
    return state, gates


@pytest.mark.parametrize("ollama_up", [True, False])
def test_doubles_pass_all_steps_and_gates(make_services, ollama_up):
    services = make_services(doubles=True, ollama=FakeOllama(lambda _: '{"chosen": []}', up=ollama_up))
    service, run = start(services)
    state, gates = finish(service, run.run_id)
    service.stop()
    assert (state.status, gates) == ("finished", ["C1", "C2", "C3"])
    rows = services.store.traces(run.run_id)
    assert {r["step"] for r in rows if r["kind"] == "step"} == set(range(1, 14))
    assert {r["agent_id"] for r in rows if r["kind"] == "agent"} == set(services.registry.design)


def test_rejecting_a_gate_ends_the_run(make_services):
    service, run = start(make_services(doubles=True))
    service.wait(run.run_id)
    service.approve(run.run_id, "C1", APPROVE | {"decision": "reject"})
    assert service.wait(run.run_id).status == "rejected"
    service.stop()


def test_failing_agent_is_routed_and_the_run_goes_on(make_services):
    services = make_services(doubles=True)

    async def broken(task, ctx):
        raise ValueError("synthetic fault")

    services.registry.get("M15.3").run = broken
    service, run = start(services)
    state, _ = finish(service, run.run_id)
    service.stop()
    assert state.status == "finished"
    routed = [r for r in services.store.traces(run.run_id) if r["agent_id"] == "M01.6" and r["step"] == 6]
    assert routed and routed[0]["status"] == "ok"


@pytest.mark.parametrize("kill_at", [2, 6, 11])
def test_killed_run_resumes_without_repeating_work(tmp_path, kill_at):
    """Kill the process inside a step, start again and compare the trace."""
    args = [sys.executable, "-m", "tests.integration.crash_worker", str(tmp_path)]
    first = subprocess.Popen([*args, str(kill_at)], cwd=BACKEND, stdout=subprocess.PIPE, text=True)
    first.wait(60)
    assert first.returncode == 9
    second = subprocess.run([*args, "0"], cwd=BACKEND, capture_output=True, text=True, timeout=60)
    report = json.loads(second.stdout.strip().splitlines()[-1])
    assert report["status"] == "finished"
    assert report["repeated"] == []
    assert report["steps"] == list(range(1, 14))


def test_run_waiting_at_a_gate_survives_a_kill(tmp_path):
    args = [sys.executable, "-m", "tests.integration.crash_worker", str(tmp_path)]
    first = subprocess.run([*args, "gate"], cwd=BACKEND, capture_output=True, text=True, timeout=60)
    assert first.returncode == 9
    second = subprocess.run([*args, "0"], cwd=BACKEND, capture_output=True, text=True, timeout=60)
    report = json.loads(second.stdout.strip().splitlines()[-1])
    assert report["status"] == "finished" and report["repeated"] == []


def test_engine_loop_leaves_the_caller_free(make_services):
    services = make_services(doubles=True)
    service, run = start(services)
    begun = time.perf_counter()
    services.store.run(run.run_id)
    assert time.perf_counter() - begun < 1
    service.wait(run.run_id)
    service.stop()
