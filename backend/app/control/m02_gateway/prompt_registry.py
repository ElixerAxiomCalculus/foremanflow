from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jinja2 import Environment, StrictUndefined
from pydantic import BaseModel

from app.contracts import ControlNote, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.hashing import stable_hash


@dataclass(frozen=True)
class Prompt:
    agent_id: str
    version: str
    text: str


def newest_version(root: Path, agent_id: str) -> Path:
    """Highest numbered prompt file of an agent."""
    files = [p for p in (root / agent_id).glob("v*.md") if re.fullmatch(r"v\d+", p.stem)]
    if not files:
        raise FileNotFoundError(f"no prompt for {agent_id}")
    return max(files, key=lambda p: int(p.stem[1:]))


def bind_schema(text: str, schema: type[BaseModel]) -> str:
    env = Environment(undefined=StrictUndefined, autoescape=False)
    return env.from_string(text).render(schema=json.dumps(schema.model_json_schema()))


def cache_key(prompt: Prompt, model: str, options: dict[str, Any], body: str) -> str:
    return stable_hash([prompt.agent_id, prompt.version, model, options, prompt.text, body])


class PromptStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def load(self, agent_id: str, schema: type[BaseModel]) -> Prompt:
        path = newest_version(self.root, agent_id)
        return Prompt(agent_id, path.stem, bind_schema(path.read_text(encoding="utf-8"), schema))

    def versions(self) -> dict[str, str]:
        folders = sorted(p for p in self.root.iterdir() if p.is_dir())
        return {p.name: newest_version(self.root, p.name).stem for p in folders}


class PromptRegistry(BaseAgent):
    manifest = manifest("M02.4", "Prompt Registry", "worker", "", "ControlNote")
    sub_agents = {"Version store": newest_version, "Schema binder": bind_schema, "Response cache": cache_key}

    async def run(self, task: Task, ctx: Context) -> Result:
        store = PromptStore(ctx.settings.prompt_dir)
        values = {"versions": store.versions(), "cached_replies": len(ctx.qwen.cache)}
        return Result.of([ControlNote(agent_id="M02.4", topic="prompts", values=values)])
