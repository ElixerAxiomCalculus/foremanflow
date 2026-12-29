"""Test doubles for agents, small models and the Ollama client."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import numpy as np

from app.contracts import AgentManifest, ControlNote, Result
from app.core.agent import BaseAgent
from app.core.prompting import QWEN_AGENTS
from app.core.registry import Registry
from app.nlp.hub import EntitySpan


def double_for(design: dict[str, Any]) -> BaseAgent:
    """An agent that only leaves a note, shaped like the real one."""

    class Double(BaseAgent):
        manifest = AgentManifest(
            id=design["id"],
            name=design["name"],
            kind=design["kind"],
            reads=[],
            writes=["ControlNote"],
            model_route="qwen" if design["id"] in QWEN_AGENTS else "none",
        )
        sub_agents = {name: (lambda: None) for name in design["sub_agents"]}

        async def run(self, task: Any, ctx: Any) -> Result:
            return Result.of([ControlNote(agent_id=design["id"], topic="double", values={"loop": task.loop})])

    return Double()


def fill_with_doubles(registry: Registry, only_missing: bool = True) -> Registry:
    for agent_id, design in registry.design.items():
        if not only_missing or agent_id not in registry.agents:
            registry.register(double_for(design))
    return registry


class FakeOllama:
    """Stands in for the Ollama client; replies come from a function or list."""

    def __init__(self, reply: Callable[[list[dict[str, str]]], str] | list[str] | None = None, up: bool = True):
        self.reply = reply
        self.up = up
        self.calls: list[dict[str, Any]] = []

    async def list(self) -> Any:
        if not self.up:
            raise ConnectionError("refused")
        return SimpleNamespace(models=[SimpleNamespace(model="qwen3:8b")])

    async def chat(self, **request: Any) -> Any:
        self.calls.append(request)
        if isinstance(self.reply, list):
            text = self.reply.pop(0)
        elif self.reply is None:
            text = "{}"
        else:
            text = self.reply(request["messages"])
        return SimpleNamespace(message=SimpleNamespace(content=text), prompt_eval_count=10, eval_count=5)


STOP = {"the", "a", "an", "of", "and", "in", "is", "this", "company", "to", "for", "with", "on", "its", "has"}


def words(text: str) -> list[str]:
    return [w.rstrip("s") for w in re.findall(r"[a-z]+", text.lower()) if w not in STOP]


class FakeHub:
    """Deterministic stand-in for the small models, based on shared words."""

    reason = "the model did not run"

    def __init__(self, entities: dict[str, list[str]] | None = None) -> None:
        self.terms = entities or {}

    def trim(self) -> None:
        """Holds no memory worth giving back."""

    def state(self) -> dict[str, str]:
        return dict.fromkeys(("entities", "entailment", "embeddings", "reranker"), "loaded")

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), 1024), np.float32)
        for row, text in enumerate(texts):
            for word in words(text):
                out[row, int(hashlib.md5(word.encode()).hexdigest(), 16) % 1024] += 1
            out[row] /= np.linalg.norm(out[row]) or 1
        return out

    def rerank(self, query: str, texts: list[str]) -> list[float]:
        q = set(words(query))
        return [len(q & set(words(t))) / max(1, len(q)) for t in texts]

    def entities(self, text: str, labels: list[str], threshold: float = 0.5) -> list[EntitySpan]:
        found = []
        for label in labels:
            for term in self.terms.get(label, []):
                for m in re.finditer(re.escape(term), text, re.IGNORECASE):
                    found.append(EntitySpan(m.group(0), label, m.start(), m.end(), 0.9))
        return found

    def entail_pairs(self, pairs: list[tuple[str, str]]) -> list[float]:
        return [self.entail(p, [h])[0] for p, h in pairs]

    def entail(self, premise: str, hypotheses: list[str]) -> list[float]:
        have = set(words(premise))
        negative = bool(re.search(r"\b(not|no|never|without)\b", premise.lower()))
        out = []
        for hypothesis in hypotheses:
            want = set(words(hypothesis))
            share = len(want & have) / max(1, len(want))
            same_side = negative == bool(re.search(r"\bnot\b", hypothesis))
            out.append(share if same_side else 0.05)
        return out


def as_json(value: Any) -> str:
    return json.dumps(value)
