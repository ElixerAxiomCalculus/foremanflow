from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal, Protocol

from pydantic import Field

from app.contracts.base import Kind, Problem, Record, Status, Strict, Usage

if TYPE_CHECKING:
    from app.core.context import Context


class AgentManifest(Strict):
    id: str
    name: str
    kind: Kind
    reads: list[str]
    writes: list[str]
    model_route: Literal["none", "small", "qwen"] = "none"
    max_tries: int = 2
    timeout_s: int = 120
    token_cap: int = 0


class Task(Strict):
    run_id: str | None
    step: int = 0
    wave: int = 0
    loop: int = 0
    params: dict[str, Any] = Field(default_factory=dict)


class Result(Strict):
    status: Status
    records: list[Any] = Field(default_factory=list)
    problems: list[Problem] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)

    @classmethod
    def of(cls, records: list[Record], problems: list[Problem] | None = None) -> Result:
        return cls(status="partial" if problems else "ok", records=records, problems=problems or [])

    @classmethod
    def missing(cls, what: str, records: list[Record] | None = None) -> Result:
        """Partial result that names the absent input."""
        problem = Problem(code="missing_input", message=f"No {what} available")
        return cls(status="partial", records=records or [], problems=[problem])


class Agent(Protocol):
    manifest: AgentManifest

    async def run(self, task: Task, ctx: Context) -> Result: ...
