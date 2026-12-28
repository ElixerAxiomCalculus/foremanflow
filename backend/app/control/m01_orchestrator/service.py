from __future__ import annotations

import asyncio
import threading
from collections.abc import Coroutine
from typing import Any

from langgraph.types import Command

from app.contracts import RunState, new_id
from app.control.m01_orchestrator.approval_gatekeeper import apply_c1, apply_c2
from app.control.m01_orchestrator.dispatcher import limiter
from app.control.m01_orchestrator.graph import LAST_STEP, Flow
from app.control.m01_orchestrator.state_manager import open_checkpointer, runs_to_resume, save_state
from app.core.context import Services
from app.core.errors import NotFound, OutOfOrder
from app.core.logging import get_logger
from app.core.runner import Job, Runner
from app.version import RUN_FORMAT, VERSION

log = get_logger("runs")
# Drafts are checked in the step that words the report.
CHECK_STEP = 12
SET_ASIDE = "This run was begun by another version of ForemanFlow and cannot go on. Its inputs are saved."
ENDED = {"finished", "failed", "rejected", "cancelled"}


class RunService:
    """Runs the graph on its own event loop, away from the API."""

    def __init__(self, services: Services) -> None:
        self.services = services
        self.store = services.store
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, name="runs", daemon=True)
        self.tasks: dict[str, asyncio.Task[None]] = {}
        self.asking: dict[str, asyncio.Lock] = {}
        # An approval and a cancellation may arrive together.
        self.deciding = threading.Lock()
        self._saver: Any = None
        self.graph: Any = None

    def start(self) -> None:
        self.thread.start()
        self.submit(self._open()).result(60)
        self._set_aside()
        for state in runs_to_resume(self.store):
            log.info("run_resumed", run_id=state.run_id, step=state.step)
            self.submit(self._resume_started(state)).result(60)

    def _set_aside(self) -> None:
        """A run whose saved state belongs to another version cannot go on; its inputs stay."""
        for state in self.store.runs(("queued", "running", "resuming", "waiting")):
            if state.run_format != RUN_FORMAT:
                log.warning("run_set_aside", run_id=state.run_id, run_format=state.run_format)
                self._mark(str(state.run_id), "cancelled", message=SET_ASIDE)

    def submit(self, work: Coroutine[Any, Any, Any]) -> Any:
        return asyncio.run_coroutine_threadsafe(work, self.loop)

    async def _open(self) -> None:
        settings = self.services.settings
        self._saver = open_checkpointer(settings.resolve(settings.checkpoint_db))
        saver = await self._saver.__aenter__()
        size = self.services.config.get("budgets", "max_concurrency")
        self.graph = Flow(self.services, limiter(size)).build(saver)

    def stop(self) -> None:
        self.submit(self._close()).result(30)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(10)
        self.services.compute.close()

    async def _close(self) -> None:
        for task in self.tasks.values():
            task.cancel()
        await asyncio.gather(*self.tasks.values(), return_exceptions=True)
        await self._saver.__aexit__(None, None, None)

    def create(self, state: RunState, key: str | None = None) -> RunState:
        if key and state.company_id and (existing := self.store.run_by_key(state.company_id, key)):
            return existing
        run_id = state.run_id or new_id()
        state = state.model_copy(
            update={"id": run_id, "run_id": run_id, "app_version": VERSION, "run_format": RUN_FORMAT}
        )
        self.store.save_run(state, key)
        self.submit(self._spawn(run_id, {"run_id": run_id, "wave": 0}))
        return state

    async def _resume_started(self, state: RunState) -> None:
        run_id = str(state.run_id)
        snapshot = await self.graph.aget_state(self._config(run_id))
        if snapshot.next and any(t.interrupts for t in snapshot.tasks) and state.status != "resuming":
            await self._pause(run_id, snapshot)
            return
        await self._spawn(run_id, None if snapshot.next else {"run_id": run_id, "wave": 0})

    def _config(self, run_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": run_id}, "recursion_limit": 500}

    async def _spawn(self, run_id: str, payload: Any) -> None:
        state = self.store.run(run_id)
        if state is not None and state.status == "cancelled":
            return
        self.tasks[run_id] = asyncio.create_task(self._drive(run_id, payload))

    async def _drive(self, run_id: str, payload: Any) -> None:
        try:
            await self.graph.ainvoke(payload, self._config(run_id), durability="sync")
            snapshot = await self.graph.aget_state(self._config(run_id))
            if snapshot.next:
                await self._pause(run_id, snapshot)
                return
            status = "rejected" if snapshot.values.get("rejected") else "finished"
            self._mark(run_id, status)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            log.exception("run_failed", run_id=run_id)
            self._mark(run_id, "failed", message=f"{type(error).__name__}")

    async def _pause(self, run_id: str, snapshot: Any) -> None:
        gate = snapshot.next[0].removeprefix("gate_")
        self._mark(run_id, "waiting", pending_gate=gate)

    def _mark(self, run_id: str, status: str, **changes: Any) -> None:
        state = self.store.run(run_id)
        if state is None:
            return
        changes.setdefault("pending_gate", None)
        save_state(self.store, state, status=status, **changes)
        self.store.trace(
            run_id=run_id,
            kind="run",
            step=state.step,
            status=status,
            payload={"gate": changes["pending_gate"]},
        )

    def pending(self, run_id: str) -> dict[str, Any] | None:
        """What the approver sees at the current gate."""
        state = self.store.run(run_id)
        if state is None or state.status != "waiting":
            return None
        snapshot = self.submit(self.graph.aget_state(self._config(run_id))).result(30)
        waiting = [i.value for t in snapshot.tasks for i in t.interrupts]
        return waiting[0] if waiting else None

    def check_edits(self, run_id: str, gate: str, edits: dict[str, Any]) -> None:
        """Refuse bad edits before the run moves on."""
        state = self.store.run(run_id)
        if not edits or state is None or state.pending_gate != gate:
            return
        ctx = Runner(self.services).context("M01.4", state)
        if gate == "C1":
            apply_c1(ctx, edits)
        elif gate == "C2":
            apply_c2(ctx, edits)

    def approve(self, run_id: str, gate: str, decision: dict[str, Any]) -> RunState:
        with self.deciding:
            state = self.store.run(run_id)
            if state is None:
                raise NotFound("run not found")
            if state.status != "waiting" or state.pending_gate != gate:
                raise OutOfOrder(f"run is not waiting for {gate}", status=state.status, pending=state.pending_gate)
            state = save_state(self.store, state, status="resuming", pending_gate=None)
        self.submit(self._spawn(run_id, Command(resume=decision)))
        return state

    async def _cancel(self, run_id: str) -> RunState:
        task = self.tasks.get(run_id)
        if task is not None and not task.done():
            task.cancel()
            await asyncio.wait([task])
        with self.deciding:
            state = self.store.run(run_id)
            if state is None:
                raise NotFound("run not found")
            if state.status in ENDED - {"cancelled"}:
                raise OutOfOrder("the run has already ended", status=state.status)
            if state.status != "cancelled":
                self._mark(run_id, "cancelled", message="cancelled on request")
        return self.store.run(run_id) or state

    def cancel(self, run_id: str, timeout: float = 60) -> RunState:
        """Stop a run for good; its stored records stay."""
        return self.submit(self._cancel(run_id)).result(timeout)

    def wait(self, run_id: str, timeout: float = 60) -> RunState:
        """Block until the run pauses or ends."""

        async def idle() -> None:
            await asyncio.sleep(0)
            while (task := self.tasks.get(run_id)) and not task.done():
                await asyncio.wait([task])

        self.submit(idle()).result(timeout)
        state = self.store.run(run_id)
        if state is None:
            raise NotFound("run not found")
        return state

    async def _ask(self, state: RunState, question: str) -> dict[str, Any]:
        """The answerer, then the four checkers and the final decision on its wording."""
        runner, mark = Runner(self.services), new_id()[:8]
        async with self.asking.setdefault(str(state.run_id), asyncio.Lock()):
            done = await runner.execute(Job(f"M24.5#{mark}", LAST_STEP, params={"question": question}), state)
            if any(kind == "Paragraph" for kind, _ in done["records"]):
                await asyncio.gather(*(runner.execute(Job(f"M22.{n}#{mark}", CHECK_STEP), state) for n in range(1, 5)))
                await runner.execute(Job(f"M22.5#{mark}", CHECK_STEP), state)
        return done

    def ask(self, state: RunState, question: str, timeout: float = 600) -> dict[str, Any]:
        return self.submit(self._ask(state, question)).result(timeout)

    def run_agent(self, agent_id: str, state: RunState, params: dict[str, Any], timeout: float = 300) -> dict[str, Any]:
        """Run one agent outside a full run, for imports, chat and questions."""
        job = Job(f"{agent_id}#{new_id()[:8]}", 0, 0, 0, params)
        return self.submit(Runner(self.services).execute(job, state)).result(timeout)
