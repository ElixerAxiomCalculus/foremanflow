from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from app.core.logging import get_logger
from app.repository.db.peer_groups import add_peer_groups

log = get_logger("migrations")
Step = Callable[[sqlite3.Connection], None]
# The number of a step is the version that the database has after it. Version 1 is the schema of the first release.
STEPS: dict[int, Step] = {2: add_peer_groups}
KEEP = 3
NAME = re.compile(r"^(update|daily)-\d{8}-\d{6}-\d{6}$")


class NewerDatabase(RuntimeError):
    """Made by a later version of ForemanFlow; this one leaves it alone."""


class MigrationFailed(RuntimeError):
    """The upgrade stopped, and the backup is back in place."""


class DamagedDatabase(RuntimeError):
    """SQLite cannot read the file."""


def latest(steps: dict[int, Step]) -> int:
    return max(steps, default=1)


def version_of(path: Path) -> int:
    """0 for a file without a version: a new one, or one from before the first release."""
    try:
        with closing(sqlite3.connect(path)) as db:
            return int(db.execute("PRAGMA user_version").fetchone()[0])
    except sqlite3.DatabaseError as error:
        raise DamagedDatabase(f"{path.name} cannot be read") from error


def sound(path: Path) -> bool:
    try:
        with closing(sqlite3.connect(path)) as db:
            return bool(db.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok")
    except sqlite3.DatabaseError:
        return False


def copy(source: Path, target: Path) -> None:
    """A whole copy, also while the write-ahead log holds newer pages."""
    with closing(sqlite3.connect(source)) as a, closing(sqlite3.connect(target)) as b:
        a.backup(b)


def make_backup(files: list[Path], folder: Path, kind: str = "update") -> Path:
    """Copies the databases into their own folder and keeps the newest three of this kind."""
    target = folder / f"{kind}-{datetime.now(UTC):%Y%m%d-%H%M%S-%f}"
    partial = folder / f"{target.name}.part"
    partial.mkdir(parents=True)
    for file in files:
        if file.exists():
            copy(file, partial / file.name)
    partial.rename(target)
    for old in backups(folder, kind)[KEEP:]:
        remove(old)
    return target


def remove(folder: Path) -> None:
    for file in folder.iterdir():
        file.unlink()
    folder.rmdir()


def backups(folder: Path, kind: str = "") -> list[Path]:
    """Complete backups, the newest first."""
    if not folder.exists():
        return []
    found = [p for p in folder.iterdir() if NAME.match(p.name) and p.name.startswith(kind)]
    return sorted(found, key=lambda p: p.name.split("-", 1)[1], reverse=True)


def restore(backup: Path, files: list[Path]) -> None:
    """Puts the copies back; the replaced files stay beside them with the ending .replaced."""
    for file in files:
        saved = backup / file.name
        if not saved.exists():
            continue
        for ending in ("-wal", "-shm"):
            Path(f"{file}{ending}").unlink(missing_ok=True)
        if file.exists():
            file.replace(file.with_name(f"{file.name}.replaced"))
        partial = file.with_name(f"{file.name}.part")
        partial.unlink(missing_ok=True)
        copy(saved, partial)
        partial.replace(file)


def upgrade(store: Path, others: list[Path], folder: Path, steps: dict[int, Step] | None = None) -> int:
    """Brings a stored database to the newest version, or leaves it exactly as it was."""
    steps = STEPS if steps is None else steps
    goal = latest(steps)
    if not store.exists() or store.stat().st_size == 0:
        return goal
    have = version_of(store) or 1
    if have > goal:
        raise NewerDatabase(f"the database has version {have}, this program knows {goal}")
    todo = [n for n in sorted(steps) if n > have]
    if not todo:
        return goal
    backup = make_backup([store, *others], folder)
    try:
        with closing(sqlite3.connect(store, isolation_level=None)) as db:
            db.execute("BEGIN IMMEDIATE")
            for number in todo:
                steps[number](db)
                db.execute(f"PRAGMA user_version = {number:d}")
            db.execute("COMMIT")
    except Exception as error:
        log.error("migration_failed", have=have, goal=goal, error=type(error).__name__)
        restore(backup, [store, *others])
        raise MigrationFailed(f"the database stays at version {have}") from error
    log.info("migrated", have=have, goal=goal)
    return goal


def daily(files: list[Path], folder: Path) -> Path | None:
    """One backup a day, for a database that is damaged later."""
    if not files[0].exists():
        return None
    today = f"daily-{datetime.now(UTC):%Y%m%d}"
    if any(p.name.startswith(today) for p in backups(folder, "daily")):
        return None
    # A damaged file must not push out the good copies.
    if not sound(files[0]):
        raise DamagedDatabase(f"{files[0].name} is damaged")
    return make_backup(files, folder, "daily")
