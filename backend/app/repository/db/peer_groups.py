"""Version 2 of the database: every shared record belongs to a named peer group."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from uuid import uuid4

EXAMPLE = "Synthetic bearing example"
EXAMPLE_COMPANY = "Testbed Synthetic Bearings Pvt Ltd"
# The files of the example, known by their content.
EXAMPLE_FILES = (
    "5e4726b7bff4ad9ed4f421145afa146f9a54efeca338c770e0a227c1920e6016",
    "9732069b82d19621b0bcca90a572e6c5f12e2b6548f3d14246127f9cd849e27f",
    "7ff97c8d4b7f1f6cc0fd3b25eea83ee5c95ce4352a54dcbc82064ea3cfbfc177",
    "36de0cc44fabeab7f3ad741be8c6ea7ad84b2212c12bb1dac8ddf9dd0ab90266",
)
FROM_FILE = (
    "coalesce(json_extract(payload, '$.document_id'), json_extract(payload, '$.provenance.document_id'), "
    "CASE type WHEN 'RawDocument' THEN id END)"
)


def add_group(db: sqlite3.Connection, name: str, synthetic: int) -> str:
    group, now = uuid4().hex, datetime.now(UTC).isoformat()
    body = {"id": group, "created_at": now, "name": name, "synthetic": bool(synthetic)}
    db.execute(
        "INSERT INTO shared_records (id, type, synthetic, created_at, payload) VALUES (?, 'PeerGroup', ?, ?, ?)",
        (group, synthetic, now, json.dumps(body, ensure_ascii=False)),
    )
    return group


def newest_profiles(db: sqlite3.Connection, synthetic: int) -> dict[str, str]:
    """Name of every company, by its id."""
    rows = db.execute(
        "SELECT company_id, json_extract(payload, '$.name') FROM company_records "
        "WHERE type = 'CompanyProfile' AND synthetic = ? ORDER BY seq",
        (synthetic,),
    )
    return {str(c): str(n) for c, n in rows}


def split_example(db: sqlite3.Connection, group: str) -> None:
    """Records read from the files of the example, and the firms that only these files name."""
    marks = ", ".join("?" for _ in EXAMPLE_FILES)
    db.execute("CREATE TEMP TABLE example_files (id TEXT PRIMARY KEY)")
    db.execute(
        "INSERT INTO example_files SELECT id FROM shared_records WHERE type = 'RawDocument' AND synthetic = 1 "
        f"AND json_extract(payload, '$.sha256') IN ({marks})",
        EXAMPLE_FILES,
    )
    inside = f"{FROM_FILE} IN (SELECT id FROM example_files)"
    db.execute(f"UPDATE shared_records SET group_id = ? WHERE synthetic = 1 AND {inside}", (group,))
    db.execute("DROP TABLE example_files")


def by_run(db: sqlite3.Connection, groups: dict[str, str]) -> None:
    """Records that a run found without a file go to the group of its company."""
    for company, group in groups.items():
        db.execute(
            "UPDATE shared_records SET group_id = ? WHERE group_id IS NULL AND type NOT IN ('PeerGroup', 'Firm') "
            f"AND {FROM_FILE} IS NULL AND run_id IN (SELECT id FROM runs WHERE company_id = ?)",
            (group, company),
        )


def share_firms(db: sqlite3.Connection, synthetic: int, rest: str) -> None:
    """A firm belongs to each group that holds something about it; one used by two groups is kept in both."""
    db.execute(
        "CREATE TEMP TABLE firm_groups AS SELECT DISTINCT firm_id, group_id FROM shared_records "
        "WHERE synthetic = ? AND type <> 'Firm' AND firm_id IS NOT NULL AND group_id IS NOT NULL",
        (synthetic,),
    )
    db.execute("CREATE INDEX temp.firm_groups_firm ON firm_groups (firm_id)")
    columns = "type, company_id, run_id, firm_id, synthetic, created_at"
    firms = db.execute(
        f"SELECT seq, id, supersedes, payload, {columns} FROM shared_records WHERE type = 'Firm' AND synthetic = ?",
        (synthetic,),
    ).fetchall()
    for seq, own_id, before, payload, *values in firms:
        found = db.execute("SELECT group_id FROM firm_groups WHERE firm_id = ? ORDER BY group_id", (values[3],))
        first, *others = [g for (g,) in found] or [rest]
        db.execute("UPDATE shared_records SET group_id = ? WHERE seq = ?", (first, seq))
        for group in others:
            twin = {"id": f"{own_id}-{group[:8]}", "supersedes": f"{before}-{group[:8]}" if before else None}
            body = json.dumps(json.loads(payload) | twin | {"group_id": group}, ensure_ascii=False)
            db.execute(
                f"INSERT INTO shared_records (id, supersedes, payload, group_id, {columns}) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (twin["id"], twin["supersedes"], body, group, *values),
            )
    db.execute("DROP TABLE firm_groups")


def has_files(db: sqlite3.Connection, synthetic: int) -> bool:
    query = "SELECT 1 FROM shared_records WHERE synthetic = ? AND group_id IS NULL AND type <> 'PeerGroup' LIMIT 1"
    return db.execute(query, (synthetic,)).fetchone() is not None


def sort_half(db: sqlite3.Connection, synthetic: int) -> dict[str, str]:
    """Groups for the real or the synthetic data; returns the group of each company."""
    names = newest_profiles(db, synthetic)
    example = None
    if synthetic:
        marks = ", ".join("?" for _ in EXAMPLE_FILES)
        known = f"SELECT 1 FROM shared_records WHERE json_extract(payload, '$.sha256') IN ({marks})"
        if db.execute(known, EXAMPLE_FILES).fetchone() or EXAMPLE_COMPANY in names.values():
            example = add_group(db, EXAMPLE, 1)
            split_example(db, example)
    own = [c for c, n in names.items() if not (example and n == EXAMPLE_COMPANY)]
    files_left = db.execute(
        "SELECT 1 FROM shared_records WHERE synthetic = ? AND group_id IS NULL AND type = 'RawDocument'", (synthetic,)
    ).fetchone()
    # Until now the companies shared all files, so nobody but the user can say which file is whose.
    if example and not files_left:
        rest = example
    elif own or has_files(db, synthetic):
        rest = add_group(
            db, f"Peers of {names[own[0]]}" if len(own) == 1 else "Files from before the groups", synthetic
        )
    else:
        return {c: example for c in names if example}
    groups = {c: rest if c in own else str(example) for c in names}
    by_run(db, groups)
    kept = "group_id IS NULL AND type NOT IN ('PeerGroup', 'Firm')"
    db.execute(f"UPDATE shared_records SET group_id = ? WHERE synthetic = ? AND {kept}", (rest, synthetic))
    share_firms(db, synthetic, rest)
    return groups


def add_peer_groups(db: sqlite3.Connection) -> None:
    db.execute("ALTER TABLE shared_records ADD COLUMN group_id VARCHAR(64)")
    db.execute("CREATE INDEX ix_shared_records_group_id ON shared_records (group_id)")
    guards = db.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'").fetchall()
    for name, _ in guards:
        db.execute(f"DROP TRIGGER {name}")
    for company, group in {**sort_half(db, 0), **sort_half(db, 1)}.items():
        for table in ("company_records", "runs"):
            db.execute(
                f"UPDATE {table} SET payload = json_set(payload, '$.group_id', ?) WHERE company_id = ?",
                (group, company),
            )
    db.execute(
        "UPDATE shared_records SET payload = json_set(payload, '$.group_id', group_id) WHERE group_id IS NOT NULL"
    )
    for _, sql in guards:
        db.execute(sql)
