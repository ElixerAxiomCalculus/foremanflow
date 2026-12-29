from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import Runs, Svc, run_or_404
from app.assurance.accepted import final_text
from app.contracts import Claim, ControlNote, Paragraph
from app.core.context import Services
from app.core.errors import OutOfOrder, Unavailable

router = APIRouter(prefix="/runs", tags=["questions"])


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=3, max_length=500)


class AnswerSentence(BaseModel):
    text: str
    claims: list[str]


class AnswerView(BaseModel):
    run_id: str
    question: str
    sentences: list[AnswerSentence]
    writer: str | None
    needs_new_run: bool
    proposal: dict[str, Any] | None
    message: str | None


def answer_view(svc: Services, run_id: str, note: ControlNote) -> AnswerView:
    """The checked wording, or the matching claims word for word."""
    known = svc.store.find(Claim, run_id=run_id)
    mine = set(note.values["paragraphs"])
    drafts = [p for p in svc.store.find(Paragraph, run_id=run_id, history=True) if {p.id, p.supersedes} & mine]
    checked = [p for p in drafts if p.status == "checked"]
    best = next((p for p in checked if p.writer == "qwen"), checked[-1] if checked else None)
    texts = final_text(best, known) if best else []
    return AnswerView(
        run_id=run_id,
        question=note.values["question"],
        sentences=[
            AnswerSentence(text=t, claims=s.claim_keys)
            for t, s in zip(texts, best.sentences if best else [], strict=True)
        ],
        writer=best.writer if best else None,
        needs_new_run=note.values["new_run"] is not None,
        proposal=note.values["new_run"],
        message=note.values.get("message"),
    )


@router.post("/{run_id}/questions")
def ask(run_id: str, body: Question, svc: Svc, runs: Runs) -> AnswerView:
    """Answer from stored, verified claims, or propose a new run."""
    state = run_or_404(svc, run_id)
    if state.status != "finished":
        raise OutOfOrder("the run is not finished", status=state.status, step=state.step)
    done = runs.ask(state, body.question)
    ids = {i for kind, i in done["records"] if kind == "ControlNote"}
    notes = [n for n in svc.store.find(ControlNote, run_id=run_id) if n.id in ids]
    if not notes:
        raise Unavailable("the question could not be answered", reason=[p["message"] for p in done["problems"]])
    return answer_view(svc, run_id, notes[-1])
