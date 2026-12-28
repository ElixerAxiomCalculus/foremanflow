from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from pathlib import Path

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.contracts import ControlNote, Result, RunState, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.repository.db.store import Store


def save_state(store: Store, state: RunState, **changes: object) -> RunState:
    """Save a changed copy of the run state."""
    updated = state.model_copy(update=changes)
    store.save_run(updated)
    return updated


def open_checkpointer(path: Path) -> AbstractAsyncContextManager[AsyncSqliteSaver]:
    path.parent.mkdir(parents=True, exist_ok=True)
    return AsyncSqliteSaver.from_conn_string(str(path))


def runs_to_resume(store: Store) -> list[RunState]:
    """Runs that were moving when the process stopped."""
    return store.runs(("queued", "running", "resuming"))


class StateManager(BaseAgent):
    manifest = manifest("M01.2", "State Manager", "worker", "RunState", "ControlNote")
    sub_agents = {
        "RunState store": save_state,
        "Checkpointer": open_checkpointer,
        "Resume handler": runs_to_resume,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        state = ctx.run_state()
        if state is None:
            return Result.missing("run state")
        others = [r.run_id for r in runs_to_resume(ctx.services.store) if r.run_id != ctx.run_id]
        values = {
            "status": state.status,
            "step": state.step,
            "seed": state.seed,
            "other_active_runs": len(others),
        }
        return Result.of([ControlNote(agent_id="M01.2", topic="state", values=values)])
