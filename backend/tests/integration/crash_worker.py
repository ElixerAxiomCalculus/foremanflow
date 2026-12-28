"""Child process used by the kill-and-resume tests."""

from __future__ import annotations

import json
import os
import sys
from collections import Counter
from pathlib import Path

from app.contracts import RunState
from app.control.m01_orchestrator.service import RunService
from app.core.bootstrap import build_services
from app.core.registry import Registry
from tests.conftest import make_profile, make_settings
from tests.doubles import FakeHub, FakeOllama, fill_with_doubles

APPROVE = {"decision": "approve", "edits": {}, "actor": "tester", "note": ""}
VICTIMS = {"2": "M04.3", "6": "M14.5", "11": "M22.3"}


def main(root: str, mode: str) -> None:
    settings = make_settings(Path(root))
    registry = fill_with_doubles(Registry(settings.architecture_file).load(["M01", "M02", "M25"]))
    services = build_services(settings, registry=registry, models=FakeHub())
    services.qwen.client = FakeOllama(up=False)
    if mode in VICTIMS:

        async def die(task, ctx):
            os._exit(9)

        registry.get(VICTIMS[mode]).run = die
    service = RunService(services)
    fresh = not services.store.runs()
    if fresh:
        services.store.add([make_profile()])
    service.start()
    if fresh:
        service.create(RunState(company_id="co1", synthetic=True, offline=True))
    run_id = str(services.store.runs()[0].run_id)
    state = service.wait(run_id)
    if mode == "gate":
        os._exit(9 if state.status == "waiting" else 1)
    while state.status == "waiting":
        service.approve(run_id, str(state.pending_gate), APPROVE)
        state = service.wait(run_id)
    rows = services.store.traces(run_id)
    done = Counter((r["step"], r["payload"]["loop"], r["payload"]["agent"]) for r in rows if r["kind"] == "agent")
    steps = sorted({r["step"] for r in rows if r["kind"] == "step"})
    report = {"status": state.status, "repeated": [k for k, n in done.items() if n > 1], "steps": steps}
    print(json.dumps(report), flush=True)
    service.stop()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
