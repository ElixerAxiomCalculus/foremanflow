import json

import pytest
import yaml
from fastapi.testclient import TestClient

from app.contracts import PeerGroup, RawDocument, SourceTier, utc_now
from app.core.settings import BACKEND_ROOT
from app.intake.m03_company_intake.form import fields
from app.main import create_app
from tests.conftest import make_profile
from tests.fixtures.synthetic import panel_csv


@pytest.fixture
def client(services):
    shared = PeerGroup(id="g1", name="Synthetic shared files", synthetic=True)
    second = make_profile("co2", group_id="g1").model_copy(update={"id": "p2", "name": "Second Synthetic Company"})
    real = make_profile("co3", synthetic=False).model_copy(update={"id": "p3"})
    services.store.add([shared, make_profile(group_id="g1"), second, real])
    with TestClient(create_app(services=services), base_url="http://127.0.0.1", raise_server_exceptions=False) as c:
        c.services = services
        yield c


def put(client, kind, text="synthetic text", **form):
    files = {"file": ("synthetic.csv", text, "text/csv")}
    answer = client.post("/imports", files=files, data={"kind": kind, "synthetic": "true", "group_id": "g1", **form})
    assert answer.status_code == 201, answer.text
    return answer.json()


def listed(client, query=""):
    body = client.get(f"/imports{query}").json()
    return [row["document_id"] for row in body["imports"]], body


def test_form_shows_every_field_of_the_config(client):
    table = yaml.safe_load((BACKEND_ROOT / "config" / "intake.yaml").read_text("utf-8"))
    form = client.get("/intake/form").json()
    assert [(g["id"], g["label"]) for g in form["groups"]] == [(k, v["label"]) for k, v in table["groups"].items()]
    shown = {f["id"]: f | {"group": g["id"]} for g in form["groups"] for f in g["fields"]}
    wanted = fields(table)
    assert list(shown) == list(wanted)
    for name, spec in wanted.items():
        assert {k: shown[name][k] for k in spec} == spec
    assert {s["id"]: s["required"] for s in form["stages"]} == {k: v["required"] for k, v in table["stages"].items()}
    assert all(set(s["required"]) <= set(shown) for s in form["stages"])
    assert (shown["net_sales"]["unit"], shown["export_share"]["unit"], shown["name"]["unit"]) == (
        "INR crore",
        "%",
        None,
    )
    assert shown["stage"]["options"] == list(table["stages"])


def test_private_files_are_listed_for_their_own_company_only(client):
    shared = put(client, "news")["document_id"]
    first = put(client, "company_statement", "first,1", company_id="co1", firm="First secret")["document_id"]
    second = put(client, "product_lines", "second,2", company_id="co2", firm="Second secret")["document_id"]
    ids, body = listed(client)
    assert ids == [shared] and body["total"] == 1 and "secret" not in json.dumps(body)
    ids, body = listed(client, "?company_id=co1")
    assert ids == [first, shared] and body["total"] == 2 and "Second secret" not in json.dumps(body)
    assert [r["private"] for r in body["imports"]] == [True, False]
    assert listed(client, "?company_id=co2")[0] == [second, shared]
    assert (
        listed(client, "?kind=product_lines")[0] == [] and listed(client, "?company_id=co1&kind=product_lines")[0] == []
    )
    # A real company does not see synthetic files.
    assert listed(client, "?company_id=co3")[0] == []
    assert client.get("/imports?company_id=none").status_code == 404


def test_list_repeats_the_status_and_problems_of_the_upload(client):
    good = put(client, "panel_template", panel_csv())
    bad = put(client, "panel_template", "a,b\n1,2\n")
    assert bad["problems"][0]["code"] == "columns"
    rows = client.get("/imports").json()["imports"]
    for saved, row in zip((bad, good), rows, strict=True):
        assert {k: row[k] for k in ("document_id", "kind", "status", "records", "problems")} == {
            k: saved[k] for k in ("document_id", "kind", "status", "records", "problems")
        }


def test_list_is_paged_and_leaves_out_fetched_files(client):
    made = [put(client, "news", f"synthetic {n}", firm=f"Firm {n}")["document_id"] for n in range(3)]
    fetched = RawDocument(
        origin="https://example.org/a", fetched_at=utc_now(), sha256="0" * 64, size=1, mime="text/html",
        tier=SourceTier.OPEN_WEB, run_id="r1", synthetic=True,
    )  # fmt: skip
    client.services.store.add([fetched])
    ids, body = listed(client, "?limit=2")
    assert ids == made[:0:-1] and body["total"] == 3
    assert listed(client, "?limit=2&offset=2")[0] == made[:1]
    row = body["imports"][0]
    assert (row["kind"], row["firm"], row["status"], row["problems"]) == ("news", "Firm 2", "stored", [])
    assert client.get("/imports?limit=0").status_code == 422 and client.get("/imports?kind=poem").status_code == 422


def test_withdrawn_file_leaves_the_list(client):
    kept, gone = (put(client, "news", f"synthetic {n}")["document_id"] for n in range(2))
    client.services.store.add([client.services.store.get(gone).revise(doc_type="withdrawn")])
    ids, body = listed(client)
    assert ids == [kept] and body["total"] == 1


def test_the_group_decides_whether_a_file_is_synthetic(client):
    group = client.post("/peer-groups", json={"name": "Invented group", "synthetic": True}).json()["group_id"]

    def send(**fields):
        file = {"file": ("news.txt", b"Synthetic news, invented for a test.", "text/plain")}
        return client.post("/imports", data={"kind": "news", "group_id": group, **fields}, files=file)

    assert send().status_code == 201
    [saved] = client.get("/imports").json()["imports"]
    assert saved["synthetic"] and saved["group_id"] == group
    assert send(synthetic="false").status_code == 422
