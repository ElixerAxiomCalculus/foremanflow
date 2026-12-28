from __future__ import annotations

import re
from typing import Any, get_args

from app.contracts import ControlNote, Fact, Page, ParsedDocument, RawDocument, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.prompting import QWEN_AGENTS, PromptPart, ensure_safe

SUSPICIOUS = re.compile(
    r"(ignore (all |any |the )?(previous|prior|above) (instructions|rules)|system prompt|you are now|"
    r"disregard .{0,30}instructions|as an ai|<\|im_start\|>)",
    re.IGNORECASE,
)


def quarantine(text: str) -> list[str]:
    """Instruction-like phrases found in fetched text."""
    return [m.group(0) for m in SUSPICIOUS.finditer(text)]


def typed_only(parts: list[Any]) -> list[PromptPart]:
    return ensure_safe(parts)


def tool_allowed(agent_id: str) -> bool:
    return agent_id in QWEN_AGENTS


def _refused(value: Any) -> bool:
    try:
        typed_only([value])
    except TypeError:
        return True
    return False


class InjectionShield(BaseAgent):
    manifest = manifest("M02.5", "Injection Shield", "worker", "ParsedDocument", "ControlNote")
    sub_agents = {
        "Page-text quarantine": quarantine,
        "Typed-records-only rule": typed_only,
        "Tool allow-list": tool_allowed,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        hits = {}
        for doc in ctx.read(ParsedDocument):
            found = [h for page in doc.pages for h in quarantine(page.text)]
            if found:
                hits[doc.document_id] = len(found)
        page = Page(number=1, text="probe")
        blocked = all(_refused(v) for v in ("plain text", page)) and not _is_allowed_type(RawDocument, Fact)
        values = {
            "documents_with_instructions": hits,
            "fetched_text_refused": blocked,
            "callers": sorted(QWEN_AGENTS),
        }
        return Result.of([ControlNote(agent_id="M02.5", topic="shield", values=values)])


def _is_allowed_type(*types: type) -> bool:
    return any(t in get_args(PromptPart) for t in types)
