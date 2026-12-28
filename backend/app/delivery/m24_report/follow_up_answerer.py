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

    needs_new_run: bool
    sentences: list[Sentence] = Field(default_factory=list, max_length=5)


def question_router(question: str, table: dict[str, Any]) -> dict[str, Any]:
    """Parts of the report the question is about, and whether it asks for something not computed."""
    low = question.lower()
    topics = [n for n, t in table["topics"].items() if any(re.search(rf"\b{re.escape(w)}", low) for w in t["words"])]
    sections = list(dict.fromkeys(s for n in topics for s in table["topics"][n]["sections"]))
    direct = [t for d in table["direct"].values() if re.search(d["pattern"], low) for t in d["templates"]]
    return {"sections": sections, "new_run": any(re.search(p, low) for p in table["new_run"]), "direct": direct}


def stored_result_lookup(question: str, claims: list[Claim], sections: list[str], table: dict[str, Any]) -> list[Claim]:
    """Verified claims of the routed sections, or of any section that shares words; best match first."""
    known = {c.key: c for c in claims}
    if not known:
        return []
    rows = [{"key": c.key, "text": f"{c.rendered()} {c.template_id} {c.section}".replace("_", " ")} for c in claims]
    index = lancedb.connect("memory://").create_table("claims", rows)
    index.create_fts_index("text", stem=True, remove_stop_words=True, replace=True)
    words = " ".join(w for w in re.findall(r"\w+", question.lower()) if w not in table["common"])
    hits = index.search(words, query_type="fts").limit(len(rows)).to_list() if words else []
    scores = {h["key"]: float(h["_score"]) for h in hits}
    inside = {c.key for c in claims if c.section in sections}
    pool = inside or set(scores)
    order = sorted(pool, key=lambda k: (-scores.get(k, 0.0), -known[k].value_at_stake, int(k[1:])))
    return [known[k] for k in order[: table["limits"]["claims"]]]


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
        if route["direct"]:
            found = [c for c in claims if c.template_id in route["direct"]]
        else:
            found = stored_result_lookup(question, claims, route["sections"], table)
        problems: list[Problem] = []
        out: list[Record] = []
        proposal, reply = None, None
        if route["new_run"]:
            proposal = new_run_proposer(question, state, "The question changes the inputs, so it needs a new run.")
        elif not found:
            proposal = new_run_proposer(question, state, "No verified claim of this run matches the question.")
        if found:
            plain = template_paragraph(found, "answer", "answer")
            # Inside the run no checker follows, and these sentences are verified claims word for word.
            out.append(plain if asked else plain.model_copy(update={"status": "checked"}))
        if found and asked and proposal is None:
            names, extra = [p.name for p in ctx.read(Peer)], [FounderMessage(text=question)]
            reply = await ask_for_wording(
                ctx, found, names, table["limits"]["sentences_tokens"], Answer, extra, need_all=False
            )
            if reply.value is None:
                problems.append(Problem(code="qwen_fallback", message=reply.outcome[:200], subject="answer"))
            elif reply.value.needs_new_run:
                proposal = new_run_proposer(question, state, "The stored claims do not answer the question.")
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
        }
        out.append(ControlNote(agent_id="M24.5", topic="answer", values=values))
        usage = {"usage": reply.usage} if reply else {}
        return Result(status="ok", records=out, problems=problems, **usage)
