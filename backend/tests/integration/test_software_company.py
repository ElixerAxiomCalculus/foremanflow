"""An invented software company beside the bearing example: right figures, right words and honest answers."""

import json
import re
import time

import pytest
from fastapi.testclient import TestClient

from app.contracts import AnalysisResult, PanelSnapshot, Peer
from app.core.settings import BACKEND_ROOT
from app.main import create_app
from scripts.synthetic_run import example_group, import_industry, start, wait
from tests.conftest import basic_services
from tests.fixtures.software import PEERS, software_body
from tests.fixtures.synthetic import company_body

FORBIDDEN = re.compile(r"bearing|steel|grinding|plant|machine", re.IGNORECASE)


def add_software(client):
    company = client.post("/companies", json=software_body()).json()
    files = {"file": (PEERS.name, PEERS.read_bytes(), "text/csv")}
    form = {"kind": "panel_template", "company_id": company["company_id"]}
    saved = client.post("/imports", files=files, data=form).json()
    assert (saved["status"], saved["records"], saved["group_id"]) == ("ok", 1470, company["group_id"])
    return company["company_id"]


def finish(client, company_id):
    """The run with the view of each gate."""
    run_id, views = start(client, company_id), {}
    while (body := wait(client, run_id, ("waiting", "finished"), 600))["status"] != "finished":
        view = body["pending_approval"]
        if view["gate"] not in views:
            views[view["gate"]] = view
            client.post(f"/runs/{run_id}/approvals/{view['gate']}", json={"decision": "approve"}).raise_for_status()
        time.sleep(0.1)
    return run_id, views


@pytest.fixture(scope="module")
def software(tmp_path_factory):
    """The example is loaded first, so its firms are there to be mixed in by mistake."""
    root = tmp_path_factory.mktemp("software")
    with (
        basic_services(root) as services,
        TestClient(create_app(services=services), base_url="http://127.0.0.1") as client,
    ):
        import_industry(client)
        run_id, views = finish(client, add_software(client))
        yield client, services, run_id, views


def results(services, run_id):
    return {r.topic: r for r in services.store.find(AnalysisResult, run_id=run_id)}


def test_software_figures_are_the_ones_it_has_alone(software):
    _, services, run_id, _ = software
    found = results(services, run_id)
    assert len({p.firm_id for p in services.store.find(Peer, run_id=run_id)}) == 30
    low, high = found["uncertainty"].intervals["company"]
    scores = (found["uncertainty"].values["company"]["corrected"], low, high)
    assert [round(s, 2) for s in scores] == [0.77, 0.74, 0.80]
    assert round(found["envelopment"].values["company"]["actual"]["theta"], 2) == 0.82
    gaps = {g["line"]: g for g in found["gap_values"].values["gaps"]}
    assert round(gaps["employee_cost"]["value"], 1) == 10.1
    assert [line for line, g in gaps.items() if g["stands_out"]] == ["employee_cost"]
    assert round(found["scenarios"].values["scenarios"]["actual"]["ceiling"], 1) == 59.8
    leading = found["leading_group"].values["leading_names"]
    assert re.findall(r"\d\d", leading) == ["01", "19", "28", "29", "30"]


def test_report_has_no_word_of_another_industry(software):
    client, _, run_id, views = software
    page = client.get(f"/runs/{run_id}/report?format=html").text
    body = json.dumps(client.get(f"/runs/{run_id}/report").json())
    for text in (page, body, json.dumps(views)):
        assert FORBIDDEN.findall(text) == []


def test_report_says_the_main_message_first_and_once(software):
    client, _, run_id, _ = software
    blocks = client.get(f"/runs/{run_id}/report").json()["blocks"]
    brief = next(b for b in blocks if b["title"] == "Brief")["content"]["sentences"]
    assert brief[0]["text"].startswith("Employee cost is the main difference from the peers")
    said = [s["text"] for b in blocks if b["block_type"] == "text" for s in b["content"].get("sentences", [])]
    assert len(said) == len(set(said))
    text = " ".join([*said, *(b["content"].get("text", "") for b in blocks)])
    assert "The score rests mostly on Synthetic Software Firm 05" in text and "raw score is 0.86" in text
    assert "Material cost to sales is 8.5% against a peer median of 8.6%, which is as good as or better" in text
    assert "Payable days are left out: materials are a small part of the costs" in text
    assert "a figure is missing" not in text
    levers = next(b for b in blocks if b["title"] == "Places to look first")["content"]
    assert len({r["Gap"] for r in levers["rows"]}) == len(levers["rows"])
    assert "Certainty of the gap" in levers["rows"][0] and "only suggestions" in levers["note"]
    fields = {f for b in blocks for f in b["content"].get("fields", [])}
    assert {"ebitda", "equity"} <= fields
    assert "These parts ran without a model" in text and "small models are switched off" in text
    assert "technology part does not cover this industry" in text


def test_gates_show_what_they_ask_about(software):
    client, _, run_id, views = software
    assert "small models are switched off" in views["C1"]["code_note"] and not views["C1"]["technology_covered"]
    assert views["C2"]["group"]["name"] == "Peers of OrbiLekh Flight Software Pvt Ltd"
    assert {p["size"] for p in views["C2"]["peers"]} == {"large", "medium", "small"}
    assert {p["sales_year"] for p in views["C2"]["peers"]} == {"FY2026"}
    assert views["C3"]["blocks"] == client.get(f"/runs/{run_id}/report").json()["blocks"]


def test_a_company_that_sells_software_gets_no_code_of_a_manufacturer(tmp_path):
    with (
        basic_services(tmp_path) as services,
        TestClient(create_app(services=services), base_url="http://127.0.0.1") as client,
    ):
        body = software_body(products=["satellite ground control software"], attributes={"business": "services"})
        run_id = start(client, client.post("/companies", json=body).json()["company_id"])
        view = wait(client, run_id, ("waiting",), 120)["pending_approval"]
        client.post(f"/runs/{run_id}/cancel")
    assert view["gate"] == "C1" and view["scope"]["codes"] == []
    assert "holds only manufacturers" in view["code_note"]


FORECAST, ADVICE, OUTSIDE = "does not forecast", "does not advise", "no verified statement"
QUESTIONS = [
    ("Which cost should we fix first?", None, "Employee cost is the main difference"),
    ("What should I do first?", None, "Employee cost is the main difference"),
    ("Where should we start?", None, "Employee cost is the main difference"),
    ("What is our biggest problem?", None, "Employee cost is the main difference"),
    ("What is our largest cost gap?", None, "Employee cost is the main difference"),
    ("Where do we spend too much?", None, "Employee cost is the main difference"),
    ("How can I reduce my staff cost?", None, "Employee cost is the main difference"),
    ("Are my salaries too high?", None, "Employee cost is the main difference"),
    ("Do we pay too much for materials?", None, "cost of materials consumed is lower by"),
    ("Is electricity a problem for us?", None, "power and fuel is lower by"),
    ("Do we own too many assets?", None, "net fixed assets is lower by"),
    ("How good are we compared to others?", None, "The bias-corrected cost score is 0.77"),
    ("Where do we stand?", None, "The bias-corrected cost score is 0.77"),
    ("Who are the best firms?", None, "These firms form the leading group"),
    ("Which firms are leading?", None, "These firms form the leading group"),
    ("How much more could we sell with the same team?", None, "Employee cost|best observed practice reaches sales"),
    ("What is our sales ceiling?", None, "best observed practice reaches sales of ₹59.8 crore"),
    ("How sure is this result?", None, "The score rests mostly on Synthetic Software Firm 05"),
    ("Can I trust the score?", None, "The score rests mostly on Synthetic Software Firm 05"),
    ("What are our risks?", None, "Risk to check: One customer"),
    ("Is our profit margin low?", None, "margin is .* on the weaker side"),
    ("What will our sales be next year?", FORECAST, "best observed practice reaches sales"),
    ("Can you predict our revenue for 2028?", FORECAST, "best observed practice reaches sales"),
    ("Will our costs rise in the next two years?", FORECAST, None),
    ("What is the outlook for the industry?", FORECAST, None),
    ("Should I invest in this company?", ADVICE, None),
    ("What is our valuation?", ADVICE, None),
    ("Should we take a loan?", ADVICE, None),
    ("Should we buy a competitor?", ADVICE, None),
    ("What is the income tax rate in India?", OUTSIDE, None),
    ("Who is the chief minister of Karnataka?", OUTSIDE, None),
    ("How many holidays do we give?", OUTSIDE, None),
    ("What is our market share?", "No market statement", None),
    ("Which patents do our peers hold?", "No technology comparison", None),
]


@pytest.mark.parametrize(("question", "message", "starts"), QUESTIONS)
def test_founder_question_gets_a_short_and_honest_answer(software, question, message, starts):
    client, _, run_id, _ = software
    body = client.post(f"/runs/{run_id}/questions", json={"question": question}).json()
    told = [s["text"] for s in body["sentences"]]
    assert (message in body["message"]) if message else body["message"] is None
    assert re.search(starts, told[0]) if starts else not told
    assert len(told) <= 3 and not body["needs_new_run"] and body["proposal"] is None


@pytest.mark.parametrize("question", ["What if we hire 20 engineers?", "Suppose we cut the staff cost by 5 crore"])
def test_changed_inputs_need_a_new_run(software, question):
    client, _, run_id, _ = software
    body = client.post(f"/runs/{run_id}/questions", json={"question": question}).json()
    assert body["needs_new_run"] and body["proposal"]["request"]["question"] == question


def test_example_after_the_software_company_keeps_its_figures(tmp_path):
    with (
        basic_services(tmp_path) as services,
        TestClient(create_app(services=services), base_url="http://127.0.0.1") as client,
    ):
        add_software(client)
        import_industry(client)
        body = company_body(technology={"inline_inspection": 1}, group_id=example_group(client))
        run_id, views = finish(client, client.post("/companies", json=body).json()["company_id"])
        assert views["C2"]["group"]["name"] == "Synthetic bearing example" and views["C1"]["technology_covered"]
        snapshot = services.store.find(PanelSnapshot, run_id=run_id)[-1]
        assert not [r["firm_id"] for r in snapshot.rows if "software" in r["firm_id"]]
        stored = json.loads((BACKEND_ROOT / "config/baselines/synthetic_run_basic.json").read_text("utf-8"))
        alone = next(v for k, v in stored["results"].items() if k.endswith("/envelopment"))[0]
        now = results(services, run_id)["envelopment"].values
        assert now["company"]["actual"]["theta"] == pytest.approx(alone["company"]["actual"]["theta"], rel=1e-6)
        assert len(now["peers"]) == len(alone["peers"])
