from __future__ import annotations

from collections.abc import Callable
from typing import Any, ClassVar

from app.contracts import AgentManifest, Result, Task
from app.core.context import Context


class BaseAgent:
    """Common base: one manifest and a named map of sub-agents."""

    manifest: ClassVar[AgentManifest]
    sub_agents: ClassVar[dict[str, Callable[..., Any]]]

    async def run(self, task: Task, ctx: Context) -> Result:
        raise TypeError(f"{type(self).__name__} must define run")


def manifest(
    id: str,
    name: str,
    kind: Any,
    reads: str = "",
    writes: str = "",
    route: Any = "none",
    **limits: int,
) -> AgentManifest:
    """Build a manifest from space-separated record names."""
    return AgentManifest(
        id=id, name=name, kind=kind, reads=reads.split(), writes=writes.split(), model_route=route, **limits
    )
