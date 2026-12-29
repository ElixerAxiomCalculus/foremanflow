from __future__ import annotations

import re
from typing import Any

import lancedb
from pydantic import Field

from app.assurance.accepted import accepted
from app.assurance.writing import ask_for_wording, template_paragraph
from app.contracts import (
    Claim,
    ControlNote,
    Paragraph,
    Peer,
    Problem,
    Record,
    Result,
    RunState,
    Sentence,
    Strict,
    Task,
    Verdict,
)
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.prompting import FounderMessage


class Answer(Strict):
    """What the model must return."""

    not_in_report: bool
    sentences: list[Sentence] = Field(default_factory=list, max_length=3)


def question_router(question: str, table: dict[str, Any]) -> dict[str, Any]:
    """Parts of the report the question is about, and whether ForemanFlow can answer it at all."""
    low = question.lower()
    new_run = any(re.search(p, low) for p in table["new_run"])
    declined = None
    for row in table["declined"].values() if not new_run else ():
        if re.search(row["pattern"], low) and not re.search(row["except"], low):
            shown = row["claims"] if re.search(row["only_if"], low) else []
            declined = {"message": row["message"], "claims": shown}
            break
    lines = [
        label
        for row in table["lines"].values()
        if any(re.search(rf"\b{re.escape(w)}", low) for w in row["words"])
        for label in row["labels"]
    ]
    topics = [n for n, t in table["topics"].items() if any(re.search(rf"\b{re.escape(w)}", low) for w in t["words"])]
    sections = list(dict.fromkeys(s for n in topics for s in table["topics"][n]["sections"]))
    rule: dict[str, Any] = next((d for d in table["direct"].values() if re.search(d["pattern"], low)), {})
    return {
        "sections": [rule["only"]] if "only" in rule else sections,
        "new_run": new_run,
        "declined": declined,
        "direct": rule.get("templates", []),
        "lines": lines,
    }


def named_claims(claims: list[Claim], templates: list[str]) -> list[Claim]:
    """Claims of the listed templates, in that order; the main lever is the one for the main difference."""
    main = next((c.slots["label"].value.lower() for c in claims if "label" in c.slots and is_main(c)), None)
    levers = [c for c in claims if c.template_id == "lever_value"]
    own = [c for c in levers if c.slots["label"].value.lower() == main] or levers[:1]
    out: list[Claim] = []
    for name in templates:
        out += own if name == "main_lever" else [c for c in claims if c.template_id == name]
    return out


def is_main(claim: Claim) -> bool:
    return claim.template_id.startswith("main_difference")


def line_claims(claims: list[Claim], labels: list[str], ratio_first: bool = False) -> list[Claim]:
    """Claims about the costs that the question names: the gap, its place to look and its ratio."""
    order = ("main_", "also_", "largest_", "value_", "lever_value", "fine_", "ratio_")
    order = (*order[-2:], *order[:-2]) if ratio_first else order
    hits = []
    for c in claims:
        text = c.slots["label"].value.lower() if "label" in c.slots else ""
        place = next((i for i, p in enumerate(order) if c.template_id.startswith(p)), None)
        if place is not None and any(k in text for k in labels):
            hits.append((place, int(c.key[1:]), c))
    return [c for _, _, c in sorted(hits, key=lambda h: h[:2])]


def stored_result_lookup(question: str, claims: list[Claim], sections: list[str], table: dict[str, Any]) -> list[Claim]:
    """Verified claims of the routed sections, best match first."""
    known = {c.key: c for c in claims}
    if not known:
        return []
    rows = [{"key": c.key, "text": f"{c.rendered()} {c.template_id} {c.section}".replace("_", " ")} for c in claims]
    index = lancedb.connect("memory://").create_table("claims", rows)
    index.create_fts_index("text", stem=True, remove_stop_words=True, replace=True)
    words = " ".join(w for w in re.findall(r"\w+", question.lower()) if w not in table["common"])
    hits = index.search(words, query_type="fts").limit(len(rows)).to_list() if words else []
    scores = {h["key"]: float(h["_score"]) for h in hits}
    pool = {c.key for c in claims if c.section in sections}
    order = sorted(pool, key=lambda k: (-scores.get(k, 0.0), -known[k].value_at_stake, int(k[1:])))
    return [known[k] for k in order[: table["limits"]["claims"]]]


def best_claims(question: str, claims: list[Claim], route: dict[str, Any], table: dict[str, Any]) -> list[Claim]:
    """A named cost wins, then a question with one right answer, then the routed sections. Another cost is no answer."""
    if route["declined"]:
        found = named_claims(claims, route["declined"]["claims"])
    else:
        found = (
            line_claims(claims, route["lines"], re.search(table["compares"], question.lower()) is not None)
            or named_claims(claims, route["direct"])
            or ([] if route["lines"] else stored_result_lookup(question, claims, route["sections"], table))
        )
    return found[: table["limits"]["claims"]]


def new_run_proposer(question: str, state: RunState, reason: str) -> dict[str, Any]:
    """A run request the founder can send as it is or change first."""
    request = {"company_id": state.company_id, "goals": state.goals, "depth": state.depth, "question": question}
    return {"reason": reason, "request": request}


class FollowUpAnswerer(BaseAgent):
    manifest = manifest(
        "M24.5",
        "Follow-up Answerer",
        "llm",
        "RunState Claim Verdict Peer",
        "Paragraph ControlNote",
        "qwen",
        token_cap=9000,
        timeout_s=300,
    )
    sub_agents = {
        "Question router": question_router,
        "Stored-result lookup": stored_result_lookup,
        "New-run proposer": new_run_proposer,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        state = ctx.run_state()
        asked = task.params.get("question")
        question = str(asked or (state.question if state else None) or "").strip()
        if state is None or not question:
            return Result.missing("question")
        claims = accepted(ctx.read(Claim), ctx.read(Verdict))
        if not claims:
            return Result.missing("verified claims")
        table = ctx.config.load("rules/questions")
        route = question_router(question, table)
        found = best_claims(question, claims, route, table)
        message = route["declined"]["message"] if route["declined"] else None
        problems: list[Problem] = []
        out: list[Record] = []
        proposal, reply = None, None
        if route["new_run"]:
            proposal = new_run_proposer(question, state, "The question changes the inputs, so it needs a new run.")
        elif not found and message is None:
            gone = ctx.config.load("templates/claims")["sections_missing"]
            message = next((gone[s] for s in route["sections"]), table["not_covered"])
            if route["lines"]:
                message = table["no_gap"]
        if found:
            plain = template_paragraph(found, "answer", "answer")
            # Inside the run no checker follows, and these sentences are verified claims word for word.
            out.append(plain if asked else plain.model_copy(update={"status": "checked"}))
        if found and asked and proposal is None and message is None:
            names, extra = [p.name for p in ctx.read(Peer)], [FounderMessage(text=question)]
            reply = await ask_for_wording(
                ctx, found, names, table["limits"]["sentences_tokens"], Answer, extra, need_all=False
            )
            if reply.value is None:
                problems.append(Problem(code="qwen_fallback", message=reply.outcome[:200], subject="answer"))
            elif reply.value.not_in_report:
                message = table["closest"]
            else:
                out.append(
                    Paragraph(section="answer", purpose="answer", sentences=reply.value.sentences, writer="qwen")
                )
        values = {
            "question": question,
            "sections": route["sections"],
            "claims": [c.key for c in found],
            "paragraphs": [r.id for r in out],
            "new_run": proposal,
            "message": message,
        }
        out.append(ControlNote(agent_id="M24.5", topic="answer", values=values))
        usage = {"usage": reply.usage} if reply else {}
        return Result(status="ok", records=out, problems=problems, **usage)
