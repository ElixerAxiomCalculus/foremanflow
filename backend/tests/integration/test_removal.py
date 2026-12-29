"""A deleted company leaves nothing behind, and other companies keep their work."""

import sqlite3
import zipfile
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app.contracts import CompanyProfile, RunState
from app.data import export_all
from app.main import create_app
from scripts.synthetic_run import approve_all, example_group, import_industry, start
from tests.fixtures.pdf import Sheet, pdf
from tests.fixtures.synthetic import company_body

SECRET = "Zanzibarium Synthetic Works"


def holding(settings, word):
    """Files of the data folder with this word, in any of the ways it is stored."""
    forms = [word.encode(), word.encode("utf-16-le")]
    return [p for p in settings.data_path.rglob("*") if p.is_file() and any(f in p.read_bytes() for f in forms)]


@pytest.fixture
def client(make_services):
    services = make_services()
    with TestClient(create_app(services=services), base_url="http://127.0.0.1") as c:
        c.services = services
        yield c


def test_everything_of_one_company_goes(client):
    services, settings = client.services, client.services.settings
    import_industry(client)
    group = {"group_id": example_group(client)}
    gone = client.post("/companies", json=company_body(name=SECRET, **group)).json()["company_id"]
    stays = client.post("/companies", json=company_body(**group)).json()["company_id"]
    # A group named after the company loses that name with it.
    client.post("/companies", json=company_body(name=SECRET)).raise_for_status()
    empty = client.get("/companies").json()["companies"][0]["company_id"]
    sheet = Sheet()
    sheet.line(f"{SECRET} spent 118.4 on materials.")
    files = {"file": ("synthetic-own.pdf", pdf([sheet]), "application/pdf")}
    client.post("/imports", files=files, data={"kind": "company_statement", "company_id": gone}).raise_for_status()
    first, second = start(client, gone), start(client, stays)
    approve_all(client, first)
    approve_all(client, second)
    client.get(f"/runs/{first}/report", params={"format": "html"})
    before = client.get(f"/runs/{second}/report").json()
    assert holding(settings, SECRET)

    assert client.post(f"/companies/{empty}/removal").status_code == 200
    done = client.post(f"/companies/{gone}/removal")
    assert done.json() == {"company_id": gone, "runs": 1, "files": 1}
    assert holding(settings, SECRET) == [] and holding(settings, gone) == []
    # Public facts about peers keep the random number of the run that found them, and nothing else does.
    assert holding(settings, first) in ([], [settings.store_file])
    with closing(sqlite3.connect(settings.store_file)) as db:
        for table in ("company_records", "run_records", "traces", "done_tasks"):
            assert db.execute(f"SELECT count(*) FROM {table} WHERE run_id = ?", (first,)).fetchone() == (0,)
    assert client.get(f"/companies/{gone}").status_code == 404 and client.get(f"/runs/{first}").status_code == 404
    assert client.get(f"/runs/{second}/report").json() == before
    assert client.get("/companies").json()["total"] == 1
    with closing(sqlite3.connect(settings.store_file)) as db, pytest.raises(sqlite3.IntegrityError):
        db.execute("DELETE FROM company_records")
    assert services.store.find(CompanyProfile, company_id=stays)


def test_a_moving_run_is_not_pulled_away(client):
    company = client.post("/companies", json=company_body()).json()["company_id"]
    client.services.store.save_run(RunState(id="r1", run_id="r1", company_id=company, synthetic=True, status="running"))
    assert client.post(f"/companies/{company}/removal").status_code == 409
    assert client.post("/companies/none/removal").status_code == 404


def test_the_export_holds_the_work_and_no_key(client, tmp_path):
    settings = client.services.settings
    client.post("/companies", json=company_body(name=SECRET))
    values = {"openalex_api_key": "synthetic-key-4711"}  # gitleaks:allow
    client.post("/settings/sources/openalex", json={"values": values})
    (settings.data_path / "logs").mkdir()
    (settings.data_path / "logs" / "backend.log").write_text("x")
    target = tmp_path / "out" / "all.zip"
    target.parent.mkdir()
    assert export_all(settings, target) >= 2
    with zipfile.ZipFile(target) as file:
        names = file.namelist()
        assert "store.db" in names and not [n for n in names if ".env" in n or n.startswith("logs")]
        assert SECRET.encode() in file.read("store.db")
        assert not [n for n in names if b"synthetic-key-4711" in file.read(n)]
