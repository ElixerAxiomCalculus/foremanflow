from __future__ import annotations

from app.contracts import ControlNote, Problem, RawDocument, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.hashing import sha256_file
from app.core.settings import Settings
from app.repository.vault import raw_path, save_raw


def has_metadata(file: RawDocument) -> bool:
    return bool(file.origin and file.licence and file.mime and file.fetched_at)


def intact(settings: Settings, file: RawDocument) -> bool:
    """The file exists and still matches its name."""
    path = raw_path(settings, file.sha256)
    return path.exists() and sha256_file(path) == file.sha256


class RawVault(BaseAgent):
    manifest = manifest("M09.1", "Raw Vault", "worker", "RawDocument", "ControlNote")
    sub_agents = {"Original file": save_raw, "Fetch metadata": has_metadata, "Content hash": intact}

    async def run(self, task: Task, ctx: Context) -> Result:
        files = ctx.read(RawDocument)
        if not files:
            return Result.missing("raw files")
        damaged = [f.id for f in files if not intact(ctx.settings, f)]
        bare = [f.id for f in files if not has_metadata(f)]
        values = {"files": len(files), "damaged": damaged, "without_metadata": bare}
        problems = [Problem(code="vault", message=f"{len(damaged)} files are damaged or lost")] if damaged else []
        return Result.of([ControlNote(agent_id="M09.1", topic="vault", values=values)], problems)
