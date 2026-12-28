from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import yaml
from packaging.version import Version

from app.contracts import ControlNote, IndustryPack, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.operations.packs import intact, newest


def names(body: dict[str, Any], part: str) -> set[str]:
    return {str(row.get("firm_id") or row.get("id")) for row in body[part] or []}


def version_id(old: IndustryPack | None, body: dict[str, Any]) -> str:
    """Major for other variables, minor for other members, patch for the rest."""
    if old is None:
        return "1.0.0"
    v = Version(old.version)
    if old.body["variables"] != body["variables"]:
        return f"{v.major + 1}.0.0"
    if any(names(old.body, p) != names(body, p) for p in ("peers", "taxonomy")):
        return f"{v.major}.{v.minor + 1}.0"
    return f"{v.major}.{v.minor}.{v.micro + 1}"


def valid_dates(today: date, days: int) -> tuple[date, date]:
    return today, today + timedelta(days=days)


def change_note(old: IndustryPack | None, body: dict[str, Any]) -> str:
    """What changed since the last version, in plain words."""
    if old is None:
        return "First version."
    parts = []
    if old.body["variables"] != body["variables"]:
        parts.append("The variable set changed.")
    for part, word in (("peers", "Peers"), ("taxonomy", "Capabilities")):
        before, after = names(old.body, part), names(body, part)
        if fresh := sorted(after - before):
            parts.append(f"{word} added: {', '.join(fresh)}.")
        if gone := sorted(before - after):
            parts.append(f"{word} removed: {', '.join(gone)}.")
    return " ".join(parts) or ("Details of the members changed." if old.body != body else "Approved again.")


class PackVersioner(BaseAgent):
    manifest = manifest("M26.3", "Pack Versioner", "worker", "ControlNote IndustryPack", "IndustryPack")
    sub_agents = {"Version ID": version_id, "Valid-from date": valid_dates, "Change note": change_note}

    async def run(self, task: Task, ctx: Context) -> Result:
        drafts = [n.values for n in ctx.read(ControlNote) if n.topic == "pack_draft"]
        if not drafts:
            return Result.missing("pack draft")
        body, seal = drafts[-1]["body"], drafts[-1]["signature"]
        old, today = newest(ctx.read(IndustryPack), body["industry"]), ctx.clock.today()
        if old and old.signature == seal and intact(old) and today <= old.valid_to:
            return Result.of([])
        start, end = valid_dates(today, ctx.config.get("packs", "valid_days"))
        pack = IndustryPack(
            industry=body["industry"],
            version=version_id(old, body),
            valid_from=start,
            valid_to=end,
            change_note=change_note(old, body),
            body=body,
            signature=seal,
        )
        folder = ctx.settings.data_path / "packs" / ("synthetic" if ctx.synthetic else "approved")
        folder.mkdir(parents=True, exist_ok=True)
        text = yaml.safe_dump(
            pack.model_dump(mode="json", include={*IndustryPack.model_fields} - {"id", "run_id", "created_at"}),
            sort_keys=False,
            allow_unicode=True,
        )
        (folder / f"{pack.industry}-{pack.version}.yaml").write_text(text, encoding="utf-8")
        return Result.of([pack])
