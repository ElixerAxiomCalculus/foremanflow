from __future__ import annotations

import re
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
        "ask": form.get("questions", {}).get(name),
    }


def unit_of(spec: dict[str, Any], money: str) -> str | None:
    return {"money": money, "percent": "%"}.get(spec["kind"], spec.get("unit"))


# Words around a value that belong to the sentence and not to the value.
WHO = r"(?:we|i|our (?:\w+ )?(?:company|firm|products?|markets?|customers?)|the (?:company|firm))"
PLAIN = r"(?:are|is|makes?|sells?|builds?|develops?|produces?|manufactures?|based|located|situated)"
DOING = (
    r"(?:was|were|have|has|had|mainly|mostly|currently|primarily|"
    r"made|sold|offers?|provides?|designs?|supply|serves?|use)"
)
START = re.compile(
    rf"^(?:(?:and|also|so|well|yes)[\s,]+)*(?:{WHO}\s+(?:(?:{PLAIN}|{DOING})[\s:]+)*|(?:{PLAIN}\s+)*)"
    r"(?:(?:in|at|from|for|to|into|on|with|near|a|an)\s+)*",
    re.IGNORECASE,
)
MARKET_END = re.compile(r"\s+(?:markets?|sectors?|industry|industries|customers?|segments?)$", re.IGNORECASE)
NAME_START = re.compile(
    r"^(?:we are|i am from|our company is|the company is|it is|called|named)\s+(?:called\s+|named\s+)?", re.I
)
SPAN = r"\s?[-/]\s?\d\d\b"
YEAR = re.compile(
    rf"(?:\bFY\s?|\b)(20\d\d)\s?[-/]\s?(\d\d)\b|\bFY\s?(20\d\d)\b(?!{SPAN})"
    rf"|\b(?:in|of|for|year)\s+(20\d\d)\b(?!{SPAN})",
    re.IGNORECASE,
)
NO = re.compile(r"\b(?:not?|never|isn't|aren't)\b", re.IGNORECASE)


def clean(field_id: str, text: str) -> str:
    """The value alone, without the sentence around it."""
    text = text.strip().strip(".,;:!\"'").strip()
    if field_id == "name":
        return NAME_START.sub("", text).strip()
    short = START.sub("", text).strip()
    if field_id == "markets":
        short = MARKET_END.sub("", re.sub(r"^the\s+", "", short, flags=re.IGNORECASE))
    return short or text


def year_in(text: str) -> str | None:
    """The one financial year that the words name; 2025-26 ends in 2026."""
    found = {f"FY{c or d or a[:2] + b}" for a, b, c, d in YEAR.findall(text)}
    return found.pop() if len(found) == 1 else None


def read_quote(field_id: str, quote: str, form: dict[str, Any], money: str, message: str = "") -> dict[str, Any] | None:
    """Turn the founder's own words into a proposed value; code reads the number."""
    spec = fields(form)[field_id]
    base = {"field_id": field_id, "label": spec["label"], "quote": quote, "needs_confirmation": True}
    kind = spec["kind"]
    if kind == "flag":
        return base | {"value": "no" if NO.search(quote) else "yes", "unit": None}
    if kind == "choice":
        low = quote.lower()
        more = form.get("words", {}).get(field_id, {})
        words = {o: [o.replace("_", " "), *more.get(o, [])] for o in spec["options"]}
        order = [*more, *spec["options"]]
        hit = next((o for o in order if any(re.search(rf"\b{re.escape(w)}\b", low) for w in words[o])), None)
        return base | {"value": hit, "unit": None} if hit else None
    if kind == "text":
        value = clean(field_id, quote)
        return base | {"value": value, "unit": None} if value else None
    if kind == "list":
        parts = [clean(field_id, p) for p in re.split(r",|;|\band\b|&", quote)]
        parts = list(dict.fromkeys(p for p in parts if p))
        return base | {"value": parts, "unit": None} if parts else None
    found = parse_quantity(quote, None if kind == "money" else unit_of(spec, money))
    if found is None:
        return None
    if kind == "percent" and found.unit not in ("%", ""):
        return None
    period = year_in(quote) or year_in(message)
    return base | {
        "value": str(found.value),
        "unit": found.unit or None,
        "unit_missing": not found.unit,
        "period": period,
    }


def known_markets(message: str, listed: list[str]) -> list[str]:
    """Markets of our own list that the message names word for word."""
    return [m for m in listed if m != "export" and re.search(rf"\b{re.escape(m)}\b", message, re.IGNORECASE)]


def question_for(step: dict[str, Any] | None) -> str:
    if step is None:
        return "The form is complete. Shall I start the analysis?"
    if step.get("ask"):
        return str(step["ask"])
    unit = f" (in {step['unit']})" if step["unit"] else ""
    verb = "are" if re.search(r"[^s]s$", step["label"]) else "is"
    return f"What {verb} your {step['label'][0].lower() + step['label'][1:]}{unit}?"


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
            {"field_id": f, "label": specs[f]["label"], "unit": unit_of(specs[f], money)}
            for f in waiting
            if f not in form.get("words", {})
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
            found = [read_quote(m.field_id, m.quote, form, money, message) for m in reply.value.matches]
            proposed = [f for f in found if f]
            seen = known_markets(message, ctx.config.get("scope/codes", "markets"))
            if seen and "markets" in waiting and not any(f["field_id"] == "markets" for f in proposed):
                proposed.append(read_quote("markets", ", ".join(seen), form, money) or {})
            # A message that names a product also tells whether it is made or is software.
            if any(f["field_id"] == "products" for f in proposed):
                known = [read_quote(f, message, form, money) for f in form.get("words", {}) if f in waiting]
                proposed += [f for f in known if f]
            values["proposed"] = proposed
            taken = {f["field_id"] for f in values["proposed"]}
            following = next((f for f in open_fields(profile, form) if f not in taken), None)
            if following and taken:
                spec = specs[following]
                step = {
                    "field_id": following,
                    "label": spec["label"],
                    "kind": spec["kind"],
                    "unit": unit_of(spec, money),
                    "ask": form.get("questions", {}).get(following),
                }
                values |= {"next": step, "question": question_for(step)}
        note = ControlNote(agent_id="M03.1", topic="intake", values=values)
        return Result(status="ok", records=[note], problems=problems, usage=reply.usage)
