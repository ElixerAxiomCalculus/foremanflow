from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.contracts import ControlNote, JobPlan, ReportBlock, RunState, Usage
from app.control.m01_orchestrator.approval_gatekeeper import VIEWS
from app.control.m01_orchestrator.budget_guard import over_budget
from app.control.m01_orchestrator.dispatcher import fan_out, reduce_results
from app.control.m01_orchestrator.run_planner import full_plan
from app.core.context import Services
from app.core.logging import get_logger
from app.core.runner import Job, Runner

log = get_logger("graph")
LAST_STEP = 13


class GraphState(TypedDict, total=False):
    run_id: str
    wave: int
    loop_a: int
    loop_b: int
    rejected: bool
    results: Annotated[list[dict[str, Any]], reduce_results]


class Flow:
    """The fixed 13-step run graph."""

    def __init__(self, services: Services, limiter: Any) -> None:
        self.services = services
        self.runner = Runner(services)
        self.limiter = limiter
        self.pipeline = services.config.load("pipeline")
        self.default_plan = full_plan(self.pipeline)
        self.budgets = services.config.load("budgets")["run"]
        self.limits = services.config.load("recovery")["limits"]

    def run_state(self, run_id: str) -> RunState:
        state = self.services.store.run(run_id)
        if state is None:
            raise LookupError(f"run {run_id} is missing")
        return state

    def waves(self, run_id: str, step: int) -> list[list[str]]:
        plans = self.services.store.find(JobPlan, run_id=run_id) if step > 1 else []
        waves = plans[-1].steps[step] if plans else self.default_plan[step]
        return [wave for wave in waves if wave]

    def loop_of(self, state: GraphState, step: int) -> int:
        if 4 <= step <= 7:
            return state.get("loop_a", 0)
        return state.get("loop_b", 0) if step in (10, 11) else 0

    def note(self, run_id: str, topic: str, loop: int) -> dict[str, Any]:
        """Latest control decision of a loop agent."""
        notes = self.services.store.find(ControlNote, run_id=run_id)
        found = [n.values for n in notes if n.topic == topic and n.values.get("loop") == loop]
        return found[-1] if found else {}

    def stream_blocks(self, run_id: str) -> None:
        """Send approved blocks to the event stream once, in order."""
        if self.services.store.traces(run_id, kinds=("block",)):
            return
        for block in sorted(self.services.store.find(ReportBlock, run_id=run_id), key=lambda b: b.order):
            self.services.store.trace(
                run_id=run_id, kind="block", step=LAST_STEP, status="ready", payload={"block_id": block.id}
            )

    def begin(self, step: int) -> Callable[..., Any]:
        async def node(state: GraphState) -> dict[str, Any]:
            run = self.run_state(state["run_id"])
            self.services.store.save_run(run.model_copy(update={"status": "running", "step": step}))
            name = self.pipeline["steps"][step]["name"]
            self.services.store.trace(
                run_id=run.run_id, kind="step", step=step, status="started", payload={"name": name}
            )
            if step == LAST_STEP:
                self.stream_blocks(str(run.run_id))
            return {"wave": 0}

        return node

    def work(self, step: int) -> Callable[..., Any]:
        async def node(state: dict[str, Any]) -> dict[str, Any]:
            run = self.run_state(state["run_id"])
            job = Job(state["agent"], step, state["wave"], state["loop"])
            async with self.limiter:
                route = self.services.registry.get(job.agent_id).manifest.model_route
                stop = over_budget(run.usage, self.budgets, route == "qwen")
                if stop:
                    log.warning("budget_stop", run_id=run.run_id, agent=job.agent_key, reason=stop)
                    return {"results": [self.skipped(job, stop)]}
                return {"results": [await self.runner.execute(job, run)]}

        return node

    def skipped(self, job: Job, reason: str) -> dict[str, Any]:
        problem: dict[str, Any] = {"code": "budget", "message": reason, "subject": None, "details": {}}
        return {
            "agent": job.agent_key,
            "step": job.step,
            "loop": job.loop,
            "status": "failed",
            "problems": [problem],
            "records": [],
            "count": 0,
            "usage": Usage().model_dump(),
        }

    def merge(self, step: int) -> Callable[..., Any]:
        async def node(state: GraphState) -> dict[str, Any]:
            run, loop = self.run_state(state["run_id"]), self.loop_of(state, step)
            wave = state.get("wave", 0)
            agents = set(self.waves(state["run_id"], step)[wave])
            results = [
                r for r in state.get("results", []) if r["step"] == step and r["loop"] == loop and r["agent"] in agents
            ]
            recovered = await self.recover(run, step, wave, loop, [r for r in results if r["status"] == "failed"])
            usage = Usage()
            for item in [*state.get("results", []), *recovered]:
                usage = usage.plus(Usage(**item["usage"]))
            self.services.store.save_run(run.model_copy(update={"usage": usage}))
            return {"wave": wave + 1, "results": recovered}

        return node

    async def recover(
        self, run: RunState, step: int, wave: int, loop: int, failed: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Ask the failure router what to do with agents that failed."""
        if not failed or "M01.6" not in self.services.registry.agents:
            return []
        failures = [
            {
                "agent": f["agent"],
                "error_class": f["problems"][0]["code"],
                "message": f["problems"][0]["message"],
                "tries_left": self.limits["recoveries"],
            }
            for f in failed
        ]
        key = f"M01.6#w{wave}"
        routed = await self.runner.execute(Job(key, step, wave, loop, {"failures": failures}), run)
        out = [routed]
        notes = self.services.store.find(ControlNote, run_id=run.run_id)
        wanted = {f["agent"] for f in failures}
        actions = {n.values["agent"]: n.values["action"] for n in notes if n.topic == "recovery"}
        for agent in sorted(wanted):
            if actions.get(agent) in ("retry", "next_source"):
                out.append(await self.runner.execute(Job(agent, step, wave, loop), run))
        return out

    def route(self, step: int) -> Callable[..., Any]:
        def choose(state: GraphState) -> Any:
            waves = self.waves(state["run_id"], step)
            wave, loop = state.get("wave", 0), self.loop_of(state, step)
            if wave < len(waves):
                shared = {"run_id": state["run_id"], "wave": wave, "loop": loop}
                return fan_out(f"work_{step}", waves[wave], shared)
            return f"close_{step}"

        return choose

    def close(self, step: int) -> Callable[..., Any]:
        async def node(state: GraphState) -> dict[str, Any]:
            run_id = state["run_id"]
            self.services.store.trace(run_id=run_id, kind="step", step=step, status="finished", payload={})
            if step == 7 and self.note(run_id, "loop_a", state.get("loop_a", 0)).get("again"):
                return {"loop_a": state.get("loop_a", 0) + 1}
            if step == 11 and self.note(run_id, "loop_b", state.get("loop_b", 0)).get("again"):
                return {"loop_b": state.get("loop_b", 0) + 1}
            return {}

        return node

    def after(self, step: int) -> Callable[..., Any]:
        gate = self.pipeline["steps"][step].get("gate")

        def choose(state: GraphState) -> str:
            if gate:
                return f"gate_{gate}"
            for at, topic, back, cap in ((7, "loop_a", 4, "re_extractions"), (11, "loop_b", 10, "rewrites")):
                loop = int(state.get(topic, 0))  # type: ignore[call-overload]
                if step == at and 0 < loop <= self.limits[cap]:
                    if self.note(state["run_id"], topic, loop - 1).get("again") and not self.note(
                        state["run_id"], topic, loop
                    ):
                        return f"begin_{back}"
            return END if step == LAST_STEP else f"begin_{step + 1}"

        return choose

    def gate(self, step: int, gate: str) -> Callable[..., Any]:
        async def node(state: GraphState) -> dict[str, Any]:
            run = self.run_state(state["run_id"])
            view = VIEWS[gate](self.runner.context("M01.4", run))
            decision = interrupt(view)
            result = await self.runner.execute(
                Job(f"M01.4#{gate}", step, 0, 0, {"gate": gate, "decision": decision}), run
            )
            return {"results": [result], "rejected": decision["decision"] == "reject"}

        return node

    def build(self, checkpointer: Any) -> Any:
        graph = StateGraph(GraphState)
        for step in range(1, LAST_STEP + 1):
            graph.add_node(f"begin_{step}", self.begin(step))
            graph.add_node(f"work_{step}", self.work(step))
            graph.add_node(f"merge_{step}", self.merge(step))
            graph.add_node(f"close_{step}", self.close(step))
            targets = [f"work_{step}", f"close_{step}"]
            graph.add_conditional_edges(f"begin_{step}", self.route(step), targets)
            graph.add_edge(f"work_{step}", f"merge_{step}")
            graph.add_conditional_edges(f"merge_{step}", self.route(step), targets)
            following = END if step == LAST_STEP else f"begin_{step + 1}"
            gate = self.pipeline["steps"][step].get("gate")
            if gate:
                graph.add_node(f"gate_{gate}", self.gate(step, gate))
                graph.add_edge(f"close_{step}", f"gate_{gate}")
                graph.add_conditional_edges(
                    f"gate_{gate}",
                    lambda s, nxt=following: END if s.get("rejected") else nxt,
                    [following, END],
                )
            else:
                back = {7: ["begin_4"], 11: ["begin_10"]}.get(step, [])
                graph.add_conditional_edges(f"close_{step}", self.after(step), [following, *back])
        graph.add_edge(START, "begin_1")
        return graph.compile(checkpointer=checkpointer)
