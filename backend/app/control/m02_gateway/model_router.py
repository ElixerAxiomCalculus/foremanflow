from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.contracts import ControlNote, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context

if TYPE_CHECKING:
    from app.core.qwen import QwenGateway


async def qwen_route(gateway: QwenGateway) -> str:
    return "qwen" if await gateway.available() else "template"


def small_route(enabled: bool, table: dict[str, Any], task_name: str) -> str | None:
    """Pinned model name for a small-model task."""
    return table["small_models"][task_name]["name"] if enabled else None


def template_route(table: dict[str, Any], agent_id: str) -> str:
    return table["qwen_fallbacks"][agent_id]


class ModelRouter(BaseAgent):
    manifest = manifest("M02.3", "Model Router", "worker", "", "ControlNote")
    sub_agents = {
        "Qwen3 8B route": qwen_route,
        "Small-model route": small_route,
        "Template fallback": template_route,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        table = ctx.config.load("models")
        mode = await qwen_route(ctx.qwen)
        enabled = ctx.settings.small_models_enabled
        values = {
            "writing_mode": mode,
            "small": {name: small_route(enabled, table, name) for name in table["small_models"]},
            "fallbacks": {a: template_route(table, a) for a in table["qwen_fallbacks"]},
        }
        return Result.of([ControlNote(agent_id="M02.3", topic="routes", values=values)])
