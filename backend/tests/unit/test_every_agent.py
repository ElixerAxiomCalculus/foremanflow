"""Rules that hold for every registered agent."""

import inspect

import pytest

from app.contracts import RunState, Task
from app.core.registry import Registry
from app.core.runner import Job, Runner
from app.core.settings import Settings

REGISTRY = Registry(Settings(_env_file=None).architecture_file).load()


@pytest.mark.parametrize("agent_id", sorted(REGISTRY.agents))
async def test_empty_repository_gives_a_typed_answer(services, agent_id):
    """Missing input is reported, never a crash."""
    services.store.save_run(RunState(id="r1", run_id="r1", company_id="co1", synthetic=True, offline=True))
    params = {"gate": "C1", "decision": {"decision": "approve"}} if agent_id == "M01.4" else {}
    state = services.store.run("r1")
    summary = await Runner(services).execute(Job(agent_id, 1, 0, 0, params), state)
    assert summary["status"] in ("ok", "partial", "needs_human"), summary["problems"]


@pytest.mark.parametrize("agent_id", sorted(REGISTRY.agents))
async def test_undeclared_records_are_refused(services, agent_id):
    """A failing agent is reported as failed and saves nothing."""
    from app.contracts import Record, Result

    agent = type(REGISTRY.agents[agent_id])()

    async def rogue(task: Task, ctx):
        return Result(status="ok", records=[Record(run_id="r1")])

    agent.run = rogue
    services.registry.agents[agent_id] = agent
    state = RunState(id="r1", run_id="r1", company_id="co1", synthetic=True)
    summary = await Runner(services).execute(Job(agent_id, 1), state)
    assert summary["status"] == "failed" and summary["problems"][0]["code"] == "contract"


@pytest.mark.parametrize("agent_id", sorted(REGISTRY.agents))
def test_sub_agents_are_real_code(agent_id):
    for name, part in REGISTRY.agents[agent_id].sub_agents.items():
        assert callable(part), name
        assert "NotImplementedError" not in inspect.getsource(part), name
