from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.contracts import CompanyProfile, ControlNote, Problem, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.prompting import ChoicePart, FounderMessage
from app.intake.m03_company_intake.form import fields, open_fields
from app.nlp.quantities import parse_quantity


class FieldQuote(BaseModel):
    field_id: str
    quote: str = Field(max_length=200)


class ChatMap(BaseModel):
    matches: list[FieldQuote] = Field(max_length=12)


def next_step(profile: CompanyProfile | None, form: dict[str, Any]) -> dict[str, Any] | None:
    """Next open form field with its label and unit."""
    waiting = open_fields(profile, form)
    if not waiting:
        return None
    name, spec = waiting[0], fields(form)[waiting[0]]
    return {
        "field_id": name,
        "label": spec["label"],
        "kind": spec["kind"],
        "unit": unit_of(spec, "INR crore"),
    }


def unit_of(spec: dict[str, Any], money: str) -> str | None:
    return {"money": money, "percent": "%"}.get(spec["kind"], spec.get("unit"))


def read_quote(field_id: str, quote: str, form: dict[str, Any], money: str) -> dict[str, Any] | None:
    """Turn the founder's own words into a proposed value; code reads the number."""
    spec = fields(form)[field_id]
    base = {"field_id": field_id, "label": spec["label"], "quote": quote, "needs_confirmation": True}
    if spec["kind"] in ("text", "choice", "flag"):
        return base | {"value": quote.strip(), "unit": None}
    if spec["kind"] == "list":
        return base | {
            "value": [p.strip() for p in quote.replace(" and ", ",").split(",") if p.strip()],
            "unit": None,
        }
    found = parse_quantity(quote, None if spec["kind"] == "money" else unit_of(spec, money))
    if found is None:
        return None
    if spec["kind"] == "percent" and found.unit not in ("%", ""):
        return None
    return base | {"value": str(found.value), "unit": found.unit or None, "unit_missing": not found.unit}


def question_for(step: dict[str, Any] | None) -> str:
    if step is None:
        return "The form is complete. Shall I start the analysis?"
    unit = f" (in {step['unit']})" if step["unit"] else ""
    return f"What is your {step['label'][0].lower() + step['label'][1:]}{unit}?"


class IntakeInterviewer(BaseAgent):
    manifest = manifest(
        "M03.1",
        "Intake Interviewer",
        "llm",
        "CompanyProfile",
        "ControlNote",
        "qwen",
        token_cap=2400,
        timeout_s=240,
    )
    sub_agents = {
        "Form step picker": next_step,
        "Chat-to-field mapper": read_quote,
        "Follow-up question picker": question_for,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        form = ctx.config.load("intake")
        profile = ctx.latest(CompanyProfile)
        step = next_step(profile, form)
        message = task.params.get("message")
        values: dict[str, Any] = {"next": step, "question": question_for(step), "proposed": []}
        if not message:
            return Result.of([ControlNote(agent_id="M03.1", topic="intake", values=values)])
        money = ctx.config.get("variables", "canonical_unit")
        specs = fields(form)
        waiting = open_fields(profile, form)[:30]
        options: list[dict[str, Any]] = [
            {"field_id": f, "label": specs[f]["label"], "unit": unit_of(specs[f], money)} for f in waiting
        ]
        parts: list[Any] = [FounderMessage(text=message), ChoicePart(label="open_fields", options=options)]

        def check(reply: ChatMap) -> str | None:
            for match in reply.matches:
                if match.field_id not in waiting:
                    return f"field {match.field_id} is not open"
                if match.quote not in message:
                    return "quote is not in the message"
            return None

        reply = await ctx.qwen.ask(self.manifest, ChatMap, parts, check, num_predict=400)
        problems = []
        if reply.value is None:
            problems.append(Problem(code="qwen_fallback", message=f"Please use the form field: {reply.outcome}"))
        else:
            found = [read_quote(m.field_id, m.quote, form, money) for m in reply.value.matches]
            values["proposed"] = [f for f in found if f]
            taken = {f["field_id"] for f in values["proposed"]}
            following = next((f for f in open_fields(profile, form) if f not in taken), None)
            if following and taken:
                spec = specs[following]
                step = {
                    "field_id": following,
                    "label": spec["label"],
                    "kind": spec["kind"],
                    "unit": unit_of(spec, money),
                }
                values |= {"next": step, "question": question_for(step)}
        note = ControlNote(agent_id="M03.1", topic="intake", values=values)
        return Result(status="ok", records=[note], problems=problems, usage=reply.usage)
