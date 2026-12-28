from __future__ import annotations

from app.contracts import IndustryScope, ResearchBrief, Result, Task, VariableSet
from app.core.agent import BaseAgent, manifest
from app.core.context import Context


def fill(templates: list[str], words: dict[str, str]) -> list[str]:
    return [t.format(**words) for t in templates]


def finance_questions(templates: dict[str, list[str]], words: dict[str, str]) -> list[str]:
    return fill(templates["finance"], words)


def technology_questions(templates: dict[str, list[str]], words: dict[str, str]) -> list[str]:
    return fill(templates["technology"], words)


def market_questions(templates: dict[str, list[str]], words: dict[str, str]) -> list[str]:
    return fill(templates["market"], words)


class ResearchBriefWriter(BaseAgent):
    manifest = manifest("M04.5", "Research Brief Writer", "worker", "IndustryScope VariableSet", "ResearchBrief")
    sub_agents = {
        "Finance questions": finance_questions,
        "Technology questions": technology_questions,
        "Market questions": market_questions,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        scope, variables = ctx.latest(IndustryScope), ctx.latest(VariableSet)
        if scope is None or variables is None:
            return Result.missing("scope and variables")
        labels = ctx.config.load("variables")["variables"]
        words = {
            "product": scope.product,
            "inputs": ", ".join(labels[v]["label"].lower() for v in variables.inputs),
            "outputs": ", ".join(labels[v]["label"].lower() for v in variables.outputs),
        }
        table = ctx.config.load("templates/questions")
        return Result.of(
            [
                ResearchBrief(
                    questions={
                        "finance": finance_questions(table, words),
                        "technology": technology_questions(table, words),
                        "market": market_questions(table, words),
                    }
                )
            ]
        )
