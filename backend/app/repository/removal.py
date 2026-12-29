from __future__ import annotations

import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from sqlalchemy import text

from app.contracts import CompanyProfile, PanelSnapshot, RawDocument
from app.core.context import Services
from app.core.settings import home
from app.repository.db.migrations import backups, make_backup, remove
from app.repository.db.tables import CompanyRecord, RunRecord, SharedRecord
from app.repository.vault import raw_path

# Names of all peer groups; one of them may hold the name of the company.
NAMED = "SELECT id, json_extract(payload, '$.name') FROM shared_records WHERE type = 'PeerGroup'"
KEPT = [t.__tablename__ for t in (SharedRecord, CompanyRecord, RunRecord)]


def remove_company(services: Services, company_id: str) -> dict[str, int]:
    """Deletes one company with its runs, files and saved states. Public facts about peers stay for other companies."""
    store, settings = services.store, services.settings
    documents = store.find(RawDocument, company_id=company_id, history=True)
    private = [d for d in documents if d.company_id == company_id]
    # Snapshots are named after their content, so two companies may share one.
    names = {p.name for p in store.find(CompanyProfile, company_id=company_id, history=True)}
    shots = {s.file for s in store.find(PanelSnapshot, company_id=company_id, history=True) if s.file}
    with store.engine.begin() as db:
        runs = [str(r[0]) for r in db.execute(text("SELECT id FROM runs WHERE company_id = :c"), {"c": company_id})]
        db.execute(text("CREATE TEMP TABLE IF NOT EXISTS gone_runs (id TEXT)"))
        db.execute(text("CREATE TEMP TABLE IF NOT EXISTS gone_files (id TEXT)"))
        db.execute(text("DELETE FROM gone_runs"))
        db.execute(text("DELETE FROM gone_files"))
        for run in [*runs, *(f"import-{d.id}" for d in private)]:
            db.execute(text("INSERT INTO gone_runs VALUES (:i)"), {"i": run})
        for d in private:
            db.execute(text("INSERT INTO gone_files VALUES (:i)"), {"i": d.id})
        guards = list(db.execute(text("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'")))
        # The records cannot be changed or deleted in any other place; the guards are back before the end.
        for name, _ in guards:
            db.execute(text(f"DROP TRIGGER {name}"))
        for table in KEPT:
            db.execute(text(f"DELETE FROM {table} WHERE company_id = :c"), {"c": company_id})
        db.execute(text("DELETE FROM run_records WHERE run_id IN (SELECT id FROM gone_runs)"))
        made_from = "json_extract(payload, '$.document_id') IN (SELECT id FROM gone_files)"
        db.execute(text(f"DELETE FROM shared_records WHERE {made_from}"))
        for table, column in (("traces", "run_id"), ("done_tasks", "run_id"), ("runs", "id")):
            db.execute(text(f"DELETE FROM {table} WHERE {column} IN (SELECT id FROM gone_runs)"))
        for group, name in list(db.execute(text(NAMED))):
            if any(own.casefold() in str(name).casefold() for own in names):
                plain = {"g": group, "n": f"Peer files {group[:6]}"}
                db.execute(
                    text("UPDATE shared_records SET payload = json_set(payload, '$.name', :n) WHERE id = :g"), plain
                )
        for _, sql in guards:
            db.execute(text(sql))
    remove_states(settings.resolve(settings.checkpoint_db), runs)
    remove_vectors(settings.resolve(settings.vector_dir), [d.id for d in private])
    for run in runs:
        shutil.rmtree(settings.data_path / "exports" / run, ignore_errors=True)
    shutil.rmtree(settings.data_path / "learning" / company_id, ignore_errors=True)
    shutil.rmtree(settings.data_path / "taxonomy", ignore_errors=True)
    for sha in {d.sha256 for d in private} - used(services, "RawDocument", "sha256"):
        raw_path(settings, sha).unlink(missing_ok=True)
    for name in shots - used(services, "PanelSnapshot", "file"):
        (settings.data_path / "snapshots" / name).unlink(missing_ok=True)
    # Saved answers of the language model and older backups can hold words of the company.
    services.qwen.cache.clear()
    with store.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
        db.execute(text("VACUUM"))
        db.execute(text("PRAGMA wal_checkpoint(TRUNCATE)"))
    for old in backups(settings.backup_dir):
        remove(old)
    if home():
        make_backup(settings.databases, settings.backup_dir, "daily")
    return {"runs": len(runs), "files": len(private)}


def used(services: Services, kind: str, field: str) -> set[Any]:
    """Values that records of this kind still name."""
    out: set[Any] = set()
    with services.store.engine.connect() as db:
        for table in KEPT:
            query = text(f"SELECT DISTINCT json_extract(payload, '$.{field}') FROM {table} WHERE type = :k")
            out |= {row[0] for row in db.execute(query, {"k": kind})}
    return out


def remove_states(path: Path, runs: list[str]) -> None:
    if not path.exists():
        return
    with closing(sqlite3.connect(path, timeout=30, isolation_level=None)) as db:
        names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        for table in names & {"checkpoints", "writes"}:
            db.executemany(f"DELETE FROM {table} WHERE thread_id = ?", [(r,) for r in runs])
        db.execute("VACUUM")
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def remove_vectors(folder: Path, documents: list[str]) -> None:
    if not documents or not (folder / "chunks.lance").exists():
        return
    from datetime import timedelta

    import lancedb

    table = lancedb.connect(folder).open_table("chunks")
    names = ", ".join(f"'{d}'" for d in documents if d.isalnum())
    table.delete(f"document_id IN ({names})")
    # Deleted rows stay in older versions of the table until these are cleaned up.
    table.optimize(cleanup_older_than=timedelta(0), delete_unverified=True)
