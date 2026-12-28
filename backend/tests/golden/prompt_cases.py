"""Synthetic cases that show whether a prompt still does its job on the real model."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from pathlib import Path
from typing import Any

from app.assurance.writing import ask_for_wording
from app.contracts import Claim, ControlNote, JobPlan, Task
from app.core.config import read_yaml
from app.core.context import Context, Services
from app.core.prompting import FounderMessage
from app.delivery.m24_report.follow_up_answerer import Answer, question_router, stored_result_lookup
from tests.adversarial.test_false_claims import desk
from tests.conftest import make_profile

CASES = read_yaml(Path(__file__).parent / "prompts.yaml")
NAMES = ["Synthetic Alpha Bearings", "Synthetic Beta Bearings"]


def context(services: Services, agent_id: str) -> Context:
    return Context(services, services.registry.get(agent_id).manifest, "co1", "r1", synthetic=True, offline=True)


async def chat_case(services: Services, case: dict[str, Any]) -> bool:
    task = Task(run_id="r1", params={"message": case["message"]})
    result = await services.registry.get("M03.1").run(task, context(services, "M03.1"))
    note = next(r for r in result.records if isinstance(r, ControlNote))
    return {p["field_id"] for p in note.values["proposed"]} == set(case["fields"])


async def recovery_case(services: Services, case: dict[str, Any]) -> bool:
    failure = {"agent": "M07.3", "error_class": case["error_class"], "tries_left": 1, "message": "synthetic failure"}
    result = await services.registry.get("M01.6").run(
        Task(run_id="r1", params={"failures": [failure]}), context(services, "M01.6")
    )
    note = next(r for r in result.records if isinstance(r, ControlNote))
    return result.usage.calls > 0 and note.values["action"] in case["actions"]


async def plan_case(services: Services) -> bool:
    result = await services.registry.get("M01.1").run(Task(run_id="r1"), context(services, "M01.1"))
    return any(isinstance(r, JobPlan) and r.source == "qwen" for r in result.records)


async def wording_cases(services: Services) -> dict[str, dict[str, bool]]:
    _, claims, _ = desk.__wrapped__(lambda **_: services)
    groups = defaultdict(list)
    for claim in claims.values():
        groups[claim.section].append(claim)
    sections = {
        name: (await ask_for_wording(context(services, "M21.4"), found, NAMES, 900)).value is not None
        for name, found in groups.items()
    }
    brief = await ask_for_wording(context(services, "M24.3"), list(claims.values()), NAMES, 1100)
    answers = {c["name"]: await question_case(services, list(claims.values()), c) for c in CASES["questions"]}
    return {"M21.4": sections, "M24.3": {"brief": brief.value is not None}, "M24.5": answers}


async def question_case(services: Services, claims: list[Claim], case: dict[str, Any]) -> bool:
    """A safe answer, or an honest call for a new run."""
    table, question = services.config.load("rules/questions"), case["question"]
    found = stored_result_lookup(question, claims, question_router(question, table)["sections"], table)
    reply = await ask_for_wording(
        context(services, "M24.5"), found, NAMES, 700, Answer, [FounderMessage(text=question)], need_all=False
    )
    return reply.value is not None and reply.value.needs_new_run == case["needs_new_run"]


async def run_cases(services: Services) -> dict[str, dict[str, bool]]:
    """Pass or fail of every case, by agent."""
    out = await wording_cases(services)
    services.store.add([make_profile(products=[], figures=[])])
    out["M03.1"] = {c["name"]: await chat_case(services, c) for c in CASES["chat"]}
    out["M01.6"] = {c["name"]: await recovery_case(services, c) for c in CASES["recovery"]}
    out["M01.1"] = {"plan": await plan_case(services)}
    return out


def run_all(services: Services) -> dict[str, dict[str, bool]]:
    return asyncio.run(run_cases(services))
