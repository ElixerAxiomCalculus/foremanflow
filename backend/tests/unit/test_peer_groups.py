"""Peer groups: one group for each company, and older data moves into groups without a loss."""

import json
import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app.contracts import CompanyProfile, Firm, Observation, PeerGroup, RawDocument
from app.core.bootstrap import open_store
from app.core.errors import InvalidField
from app.main import create_app
from app.repository import groups
from app.repository.db.peer_groups import EXAMPLE
from scripts.synthetic_run import example_group
from tests.fixtures.software import PEERS, software_body
from tests.fixtures.synthetic import company_body, panel_csv


def bring(client, body, content):
    company = client.post("/companies", json=body).json()
    form = {"kind": "panel_template", "company_id": company["company_id"]}
    saved = client.post("/imports", files={"file": ("p.csv", content, "text/csv")}, data=form).json()
    assert saved["status"] == "ok" and saved["group_id"] == company["group_id"]
    return company["company_id"], company["group_id"]


def older(path):
    """The same database as the first version had it: one pool of files and no groups."""
    with closing(sqlite3.connect(path)) as db:
        guards = db.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'").fetchall()
        for name, _ in guards:
            db.execute(f"DROP TRIGGER {name}")
        db.execute("DELETE FROM shared_records WHERE type = 'PeerGroup'")
        db.execute("DROP INDEX ix_shared_records_group_id")
        db.execute("ALTER TABLE shared_records DROP COLUMN group_id")
        for table in ("shared_records", "company_records", "runs"):
            db.execute(f"UPDATE {table} SET payload = json_remove(payload, '$.group_id')")
        for _, sql in guards:
            db.execute(sql)
        db.execute("PRAGMA user_version = 1")
        db.commit()


def contents(path):
    """Every record without its group."""
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute("SELECT id, payload FROM shared_records WHERE type <> 'PeerGroup'").fetchall()
        rows += db.execute("SELECT id, payload FROM company_records").fetchall()
        return {i: {k: v for k, v in json.loads(p).items() if k != "group_id"} for i, p in rows}


def firms_in(store, group):
    return {o.firm_id for o in store.find(Observation, synthetic=True, group_id=group)}


@pytest.mark.parametrize("with_example", [True, False])
def test_older_data_moves_into_groups_and_nothing_is_lost(make_services, settings, with_example):
    services = make_services()
    with TestClient(create_app(services=services), base_url="http://127.0.0.1") as client:
        if with_example:
            bring(client, company_body(group_id=example_group(client)), panel_csv())
        own, _ = bring(client, software_body(), PEERS.read_bytes())
    path = settings.databases[0]
    services.store.engine.dispose()
    older(path)
    before = contents(path)
    store = open_store(settings)
    assert contents(path) == before
    named = {g.name: g.id for g in store.find(PeerGroup)}
    mine = "Peers of OrbiLekh Flight Software Pvt Ltd"
    assert set(named) == ({mine, EXAMPLE} if with_example else {mine})
    assert len(firms_in(store, named[mine])) == 30 and all("software" in f for f in firms_in(store, named[mine]))
    if with_example:
        assert len(firms_in(store, named[EXAMPLE])) == 20
        assert not firms_in(store, named[EXAMPLE]) & firms_in(store, named[mine])
    assert store.find(CompanyProfile, company_id=own)[-1].group_id == named[mine]
    for kind in (Firm, Observation, RawDocument):
        assert all(r.group_id for r in store.find(kind))
    with closing(sqlite3.connect(path)) as db, pytest.raises(sqlite3.DatabaseError, match="append"):
        db.execute("DELETE FROM shared_records")
    store.engine.dispose()


def test_a_company_uses_only_the_group_that_the_user_chose(services):
    with TestClient(create_app(services=services), base_url="http://127.0.0.1") as client:
        example = example_group(client)
        assert (
            client.post("/peer-groups", json={"name": EXAMPLE.upper(), "synthetic": True}).json()["group_id"] == example
        )
        _, first = bring(client, software_body(), PEERS.read_bytes())
        second = client.post("/companies", json=software_body(name="Second Synthetic Software")).json()
        assert second["group_id"] != first
        chosen = client.post("/companies", json=software_body(name="Third Synthetic Software", group_id=first)).json()
        assert chosen["group_id"] == first
        listed = {g["name"]: g for g in client.get("/peer-groups").json()["groups"]}
        assert listed["Peers of OrbiLekh Flight Software Pvt Ltd"]["files"] == 1
        wrong = client.post("/companies", json=software_body(name="Fourth", group_id="none"))
        assert wrong.status_code == 422


def test_real_and_synthetic_groups_never_meet(services):
    group = groups.group_named(services.store, "Synthetic peers", True)
    with pytest.raises(InvalidField):
        groups.group_of(services.store, group.id, False)
